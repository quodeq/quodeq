"""A run's place in the model-server line: wait for its turn, step aside, let go.

The rules live in ``core/run/server_queue``; the file and its lock in
``data/fs/server_queue_store``. A :class:`ServerLease` is one run's handle:
``wait_turn`` blocks until the line lets it use the server (or the wait
times out), ``should_yield`` and ``yield_turn`` are what the analysis asks
between model calls, and ``release`` hands the server on. A poll that cannot
read or lock the line is tried again on the next poll; only several failures
in a row give up, with :class:`ServerQueueUnavailable`. It counts what it
did in a :class:`QueueStats` for the run's ``settings.json``.

The clock is injected, so tests drive waits without sleeping.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from typing import Protocol

from quodeq.core.run.server_queue import (
    QueueRequest, QueueState, describe_wait, enqueue, release, should_yield, step_aside,
    try_acquire, waited_behind_count,
)
from quodeq.core.observability import NULL_LOG, LogSink
from quodeq.core.run.server_queue_policy import QueueStats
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


class ServerQueueTimeout(Exception):
    """The run waited longer than its queue timeout and gave up before starting."""


class ServerQueueUnavailable(OSError):
    """The line could not be read or locked several polls in a row; the run never started."""


class ServerLease:
    """One run's place in one server's line."""

    def __init__(
        self, store: QueueStore, request: QueueRequest, stats: QueueStats, *,
        clock: Clock | None = None, poll_s: float = DEFAULT_POLL_S, log: LogSink = NULL_LOG,
    ) -> None:
        self._store = store
        self._request = request
        self.stats = stats
        self._clock = clock or SystemClock()
        self._poll_s = poll_s
        self._held = False
        self._log = log

    @property
    def held(self) -> bool:
        """True while this run holds the server."""
        return self._held

    def _wait(self, timeout_s: float | None, *, why: str) -> float:
        """Poll the line until this run holds the server; return the seconds waited."""
        token = self._request.token
        start = self._clock.monotonic()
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
                self._clock.sleep(self._poll_s)
                continue
            failures = 0
            if state.holder is not None and state.holder.entry.token == token:
                self._held = True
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
            note = describe_wait(state, token)
            if note != last_note:
                self._log.info(f"{why} for the model server {self._store.key}: {note}")
                last_note = note
            self._clock.sleep(self._poll_s)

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
        self.stats.waited_s = self._wait(timeout_s, why="Waiting")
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

    def yield_turn(self) -> None:
        """Step aside for the run ahead, wait for our turn again, and record the gap."""
        token = self._request.token
        left_at = self._clock.now_iso()
        start = self._clock.monotonic()

        def _aside(state: QueueState) -> QueueState:
            self.stats.waited_behind = max(self.stats.waited_behind, waited_behind_count(state, token))
            return step_aside(state, token, left_at)

        self._store.transact(_aside)
        self._held = False
        self._log.info(f"Stepping aside: a manual run is waiting for the model server {self._store.key}")
        self._wait(None, why="Paused, waiting")
        seconds = self._clock.monotonic() - start
        self.stats.add_yield(left_at, self._clock.now_iso(), seconds)
        self._log.info(f"Back on the model server {self._store.key} after {seconds:.0f}s aside")

    def release(self) -> None:
        """Leave the line, holding or waiting. Safe to call more than once."""
        token = self._request.token

        def _leave(state: QueueState) -> QueueState:
            self.stats.waited_behind = max(self.stats.waited_behind, waited_behind_count(state, token))
            return release(state, token)

        try:
            self._store.transact(_leave)
        except OSError as exc:
            self._log.warning(f"Could not leave the model-server queue (a dead entry is cleaned later): {exc}")
        self._held = False
