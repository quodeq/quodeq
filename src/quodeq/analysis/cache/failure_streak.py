"""Consecutive-failure circuit breaker for the dim runner.

Tails the dim's evidence JSONL for file_done markers, counts consecutive
errors, signals run-wide cancellation when the threshold trips. Reuses
the same cancellation event that SIGTERM triggers, so workers and the
existing dispatch teardown handle the rest.
"""
from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from quodeq.analysis.errors import REASON_CIRCUIT_BREAKER
from quodeq.analysis.mcp.schemas import JSONL_MARKER_FILE_DONE, FileDoneStatus
from quodeq.core.evidence.markers import MARKER_CAUSE_KEY, FileDoneCause
from quodeq.shared import cancellation

_logger = logging.getLogger(__name__)

# How often the watcher re-reads the JSONL to find new lines. Small
# enough that a trip happens within ~poll_interval of the threshold-th
# error, large enough that we don't spin.
_POLL_INTERVAL_S = 0.5

# How long stop_and_join waits for the watcher thread to exit. Public: the
# dim runner (cache/dimension_runner.py) passes it explicitly at its own
# call site instead of relying on the default.
STOP_JOIN_TIMEOUT_S = 5.0


class CircuitBreakerError(Exception):
    """Raised by the dim runner when the failure-streak watcher trips.

    Carries the breaker reason so RunLifecycleContext.__exit__ can map
    it to exit_reason='failure_streak' on the run-level status.
    """

    def __init__(self, reason: str = REASON_CIRCUIT_BREAKER) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class FileError:
    """One failed file and the reason recorded for it."""

    file: str
    reason: str


@dataclass
class TripEvent:
    """The streak length that tripped the breaker and the errors behind it."""

    streak: int
    recent: list[FileError] = field(default_factory=list)


class FailureStreakWatcher:
    """Background watcher that trips cancellation on N consecutive errors.

    With *before_success_only* it watches for a model server that does not
    answer: it counts only ``error`` markers whose cause is ``no_answer``
    (any other error is an answer and ends the streak), and trips only while
    nothing has succeeded: no ``ok`` marker in this dimension and
    *prior_success* (the run's earlier dimensions) False. A trip there is
    provisional: calls in flight may still succeed, so the dimension runner
    settles it once the pool has drained (``cache.failure_breaker``).
    """

    def __init__(
        self, jsonl_path: Path, *, threshold: int, before_success_only: bool = False,
        prior_success: Callable[[], bool] | None = None,
    ):
        self.jsonl_path = jsonl_path
        self._threshold = threshold
        self.before_success_only = before_success_only
        self._prior_success = prior_success
        self._seen_ok = False
        self._stop = threading.Event()
        self._tripped = threading.Event()
        self._thread: threading.Thread | None = None
        self.trip_event: TripEvent | None = None

    def start(self) -> None:
        """Start the watcher thread (a no-op thread when the threshold is off)."""
        if self._threshold <= 0:
            # Still start a no-op thread so callers can rely on stop_and_join.
            self._thread = threading.Thread(target=self._noop, daemon=True)
        else:
            self._thread = threading.Thread(
                target=self._run, daemon=True,
                name=f"failure-streak-{self.jsonl_path.stem}",
            )
        self._thread.start()

    def stop_and_join(self, *, timeout: float = STOP_JOIN_TIMEOUT_S) -> None:
        """Signal the watcher to stop and wait up to ``timeout`` for it."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)

    def wait_for_trip(self, *, timeout: float) -> bool:
        """Block until the breaker trips; return whether it did within ``timeout``."""
        return self._tripped.wait(timeout=timeout)

    def _noop(self) -> None:
        self._stop.wait()

    def _run(self) -> None:
        offset = 0
        streak = 0
        recent: list[FileError] = []
        while not self._stop.is_set():
            offset, streak, recent = self._scan_once(offset, streak, recent)
            if self._maybe_trip(streak, recent):
                return  # one trip, then we're done
            self._stop.wait(timeout=_POLL_INTERVAL_S)
        # Stop was signaled (dispatch finished or raised). Do one last scan so
        # a streak written since the previous poll still trips. Without it, a
        # dispatch that fails fast and returns within a single poll interval
        # (a dead endpoint erroring every file, or a time-compressed test) can
        # finish *between* polls -- the loop then exits at the top check having
        # never scanned the errors, and the breaker misses a trip it should
        # have caught. This mirrors the periodic-persist watcher's
        # final-persist-on-stop guarantee and makes the trip independent of
        # poll timing (the slow-runner flake).
        offset, streak, recent = self._scan_once(offset, streak, recent)
        self._maybe_trip(streak, recent)

    def _maybe_trip(self, streak: int, recent: list[FileError]) -> bool:
        """Record a trip when the consecutive-error streak hits the threshold.

        Idempotent and safe to call after stop: only the first trip sets
        ``trip_event`` and requests cancellation. Returns True once a trip is
        registered so the poll loop knows to stop. If the run is already
        cancelling for another reason, set ``_tripped`` but leave
        ``trip_event`` None -- the breaker must not claim a cancellation it
        didn't cause (preserves the prior behavior).
        """
        if streak < self._threshold or self.trip_event is not None:
            return False
        if self.before_success_only and self._succeeded():
            return False
        if not cancellation.is_cancelled():
            event = TripEvent(streak=streak, recent=list(recent[-self._threshold:]))
            self.trip_event = event
            _logger.error(
                "failure-streak breaker tripped: %d consecutive errors; recent=%s",
                streak, [(e.file, e.reason) for e in event.recent],
            )
            # Named, so the dim runner can tell this cancel from a signal or a
            # provider-fatal one and release it once the dimension drains.
            cancellation.request_cancel(reason=REASON_CIRCUIT_BREAKER)
        self._tripped.set()
        return True

    def _succeeded(self) -> bool:
        """True once a file of this run was analysed: here, or in an earlier dimension.

        Latched: it can never become False again, so earlier dimensions are
        read at most until they show a success.
        """
        if not self._seen_ok and self._prior_success is not None and self._prior_success():
            self._seen_ok = True
        return self._seen_ok

    def _counts(self, entry: dict) -> bool:
        """Whether an ``error`` marker counts toward the streak."""
        return not self.before_success_only or entry.get(MARKER_CAUSE_KEY) == FileDoneCause.NO_ANSWER

    def _scan_once(
        self, offset: int, streak: int, recent: list[FileError],
    ) -> tuple[int, int, list[FileError]]:
        try:
            with self.jsonl_path.open("rb") as f:
                f.seek(offset)
                chunk = f.read()
                new_offset = f.tell()
        except OSError as e:
            _logger.warning("Could not read failure-streak JSONL %s: %s", self.jsonl_path, e)
            return offset, streak, recent
        for raw in chunk.splitlines():
            raw = raw.strip()
            if not raw:
                continue
            try:
                entry = json.loads(raw)
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            if not isinstance(entry, dict):
                continue
            if entry.get("_marker") != JSONL_MARKER_FILE_DONE:
                continue
            status = entry.get("status")
            if status == FileDoneStatus.OK:
                self._seen_ok = True
                streak = 0
                recent = []
            elif status == FileDoneStatus.ERROR and not self._counts(entry):
                streak = 0  # an answer (cut, refused as too long...): the server is up
                recent = []
            elif status == FileDoneStatus.ERROR:
                streak += 1
                recent.append(FileError(
                    file=str(entry.get("file", "?")),
                    reason=str(entry.get("reason", "")),
                ))
        return new_offset, streak, recent
