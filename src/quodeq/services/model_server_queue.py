"""A run's place in the model-server line: wait for its turn, step aside, let go.

The rules live in ``core/run/server_queue``; the file and its lock in
``data/fs/server_queue_store``. A :class:`ServerLease` is one run's handle:
``wait_turn`` blocks until the line lets it use the server (or the wait
times out), ``should_yield`` and ``yield_turn`` are what the analysis asks
between model calls, and ``release`` hands the server on. A poll that cannot
read or lock the line is tried again on the next poll; only several failures
in a row give up, with :class:`ServerQueueUnavailable`. It counts what it
did in a :class:`QueueStats` for the run's ``settings.json``, and hands each
change in its place in line to ``LeaseSinks.on_wait`` (None once it holds
the server again), so the run can show that it is waiting.

The clock is injected, so tests drive waits without sleeping.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from quodeq.core.run.server_queue import (
    QueueRequest, QueueState, describe_wait, enqueue, release, should_yield, step_aside,
    try_acquire, waited_behind_count,
)
from quodeq.core.observability import NULL_LOG, LogSink
from quodeq.core.run.queue_wait import QueueWait, queue_wait
from quodeq.core.run.server_queue_policy import QueueOutcome, QueueStats
from quodeq.shared.clock import utc_now_iso

DEFAULT_POLL_S = 2.0
MAX_FAILED_POLLS = 5
"""Polls in a row that may fail (file locked out, unreadable) before the run gives up."""


class QueueStore(Protocol):
    """The line on disk, changed atomically (``data/fs/server_queue_store.ServerQueueFile``)."""

    key: str

    def transact(self, change: Callable[[QueueState], QueueState]) -> QueueState:
        """Apply *change* under the lock and return the new line."""
        ...


class Clock(Protocol):
    """Monotonic seconds, wall time as ISO text, and a sleep."""

    def monotonic(self) -> float:
        """Seconds on a clock that never goes back."""
        ...

    def now_iso(self) -> str:
        """The wall time as ISO text."""
        ...

    def sleep(self, seconds: float) -> None:
        """Wait *seconds*."""
        ...


class SystemClock:
    """The real clock."""

    def monotonic(self) -> float:
        """``time.monotonic``."""
        return time.monotonic()

    def now_iso(self) -> str:
        """UTC now, to the second."""
        return utc_now_iso(timespec="seconds")

    def sleep(self, seconds: float) -> None:
        """``time.sleep``."""
        time.sleep(seconds)


@dataclass(frozen=True, slots=True)
class LeaseSinks:
    """Where a lease reports: log lines, and each change in its place in line."""

    log: LogSink = NULL_LOG
    on_wait: Callable[[QueueWait | None], None] | None = None


class ServerQueueTimeout(Exception):
    """The run waited longer than its queue timeout and gave up before starting."""


class ServerQueueUnavailable(OSError):
    """The line could not be read or locked several polls in a row; the run never started."""


class ServerLease:
    """One run's place in one server's line."""

    def __init__(
        self, store: QueueStore, request: QueueRequest, stats: QueueStats, *,
        clock: Clock | None = None, poll_s: float = DEFAULT_POLL_S, sinks: LeaseSinks = LeaseSinks(),
    ) -> None:
        self._store = store
        self._request = request
        self.stats = stats
        self._clock = clock or SystemClock()
        self._poll_s = poll_s
        self._held = False
        self._aside: tuple[str, float] | None = None
        self._log = sinks.log
        self._on_wait = sinks.on_wait
        self._shown: QueueWait | None = None

    @property
    def held(self) -> bool:
        """True while this run holds the server."""
        return self._held

    def _wait(
        self, timeout_s: float | None, *, why: str, stop: Callable[[], bool] | None = None,
    ) -> float | None:
        """Poll the line until this run holds the server; return the seconds waited.

        None when *stop* turned true first; the run keeps its place in line.
        """
        token = self._request.token
        start = self._clock.monotonic()
        since = self._clock.now_iso()
        last_note = None
        failures = 0
        while True:
            now_iso = self._clock.now_iso()

            def _step(state: QueueState, now_iso: str = now_iso) -> QueueState:
                queued = enqueue(state, self._request, now_iso)
                return try_acquire(queued, token, now_iso) or queued

            state = self._poll(_step, failures)
            if state is None:
                failures += 1
                if stop is not None and stop():
                    return None
                self._clock.sleep(self._poll_s)
                continue
            failures = 0
            if state.holder is not None and state.holder.entry.token == token:
                self._held = True
                self._show(None)
                # Taken on the first look: no time in line, only the file lock's.
                return 0.0 if last_note is None else self._clock.monotonic() - start
            waited = self._clock.monotonic() - start
            if timeout_s is not None and waited >= timeout_s:
                self.stats.waited_s = waited
                self.release()
                raise ServerQueueTimeout(
                    f"Gave up after waiting {waited:.0f}s for the model server {self._store.key} "
                    f"({describe_wait(state, token)}). Raise --queue-timeout or try again later."
                )
            self._show(queue_wait(state, token, server=self._store.key, aside=self._aside is not None, since=since))
            note = describe_wait(state, token)
            if note != last_note:
                self._log.info(f"{why} for the model server {self._store.key}: {note}")
                last_note = note
            if stop is not None and stop():
                return None
            self._clock.sleep(self._poll_s)

    def _show(self, wait: QueueWait | None) -> None:
        """Hand a changed place in line to ``on_wait``; a failure there never stops the wait."""
        if self._on_wait is None or wait == self._shown:
            return
        self._shown = wait
        try:
            self._on_wait(wait)
        except (OSError, ValueError) as exc:  # a status.json write; the wait goes on
            self._log.warning(f"Could not show the model-server wait: {exc}")

    def _poll(self, step: Callable[[QueueState], QueueState], failures: int) -> QueueState | None:
        """One look at the line; None when it could not be read or locked this time."""
        try:
            return self._store.transact(step)
        except OSError as exc:
            if failures + 1 >= MAX_FAILED_POLLS:
                self.release()
                raise ServerQueueUnavailable(
                    f"Could not use the model-server queue for {self._store.key}: {exc}"
                ) from exc
            self._log.warning(f"Could not read the model-server queue, trying again: {exc}")
            return None

    def wait_turn(self, timeout_s: float | None) -> None:
        """Block until this run may use the server. Raises ServerQueueTimeout after *timeout_s*."""
        self.stats.waited_s = self._wait(timeout_s, why="Waiting") or 0.0
        if self.stats.waited_s:
            self._log.info(f"Model server {self._store.key} is ours after {self.stats.waited_s:.0f}s in line")

    def should_yield(self) -> bool:
        """True when a run ahead in line (a manual run) is waiting for the server we hold."""
        if not self._held:
            return False
        token = self._request.token
        try:
            state = self._store.transact(lambda s: s)
        except OSError as exc:
            self._log.warning(f"Could not read the model-server queue; carrying on: {exc}")
            return False
        self.stats.waited_behind = max(self.stats.waited_behind, waited_behind_count(state, token))
        return should_yield(state, token)

    def yield_turn(self, stop: Callable[[], bool] | None = None) -> bool:
        """Step aside for the run ahead and wait for the turn back (see :meth:`resume`).

        When the line cannot be changed to step aside, the run still holds
        the server and carries on: True.
        """
        token = self._request.token
        left_at = self._clock.now_iso()

        def _aside(state: QueueState) -> QueueState:
            self.stats.waited_behind = max(self.stats.waited_behind, waited_behind_count(state, token))
            return step_aside(state, token, left_at)

        try:
            self._store.transact(_aside)
        except OSError as exc:
            self._log.warning(f"Could not step aside on the model server; keeping the turn: {exc}")
            return True
        self._held = False
        self._aside = (left_at, self._clock.monotonic())
        self._log.info(f"Stepping aside: a manual run is waiting for the model server {self._store.key}")
        return self.resume(stop)

    def resume(self, stop: Callable[[], bool] | None = None) -> bool:
        """Wait in line for the turn back after a step aside.

        True once the run holds the server again. False when *stop* (a
        cancel, the time limit) turned true first: the run keeps its place
        and may call this again. Raises OSError when the line could not be
        used; the run has then left it and must not call the server again.
        """
        if self._held:
            return True
        try:
            if self._wait(None, why="Paused, waiting", stop=stop) is None:
                return False
        except OSError:
            self._end_aside()
            self.stats.outcome = QueueOutcome.UNAVAILABLE
            raise
        seconds = self._end_aside()
        self._log.info(f"Back on the model server {self._store.key} after {seconds:.0f}s aside")
        return True

    def _end_aside(self) -> float:
        """Record the step aside that ends now in the stats; its seconds."""
        if self._aside is None:
            return 0.0
        left_at, start = self._aside
        self._aside = None
        seconds = self._clock.monotonic() - start
        self.stats.add_yield(left_at, self._clock.now_iso(), seconds)
        return seconds

    def release(self) -> None:
        """Leave the line, holding or waiting. Safe to call more than once."""
        token = self._request.token
        self._end_aside()  # a run that ends while aside still records the gap
        self._show(None)

        def _leave(state: QueueState) -> QueueState:
            self.stats.waited_behind = max(self.stats.waited_behind, waited_behind_count(state, token))
            return release(state, token)

        try:
            self._store.transact(_leave)
        except OSError as exc:
            self._log.warning(f"Could not leave the model-server queue (a dead entry is cleaned later): {exc}")
        self._held = False
