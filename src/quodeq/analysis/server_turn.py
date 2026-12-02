"""Between model calls, an automated run steps aside when a manual run waits for the server.

Every model call of a run goes through :func:`server_turn`. With no gate
installed (a CLI or cloud provider, a dry run, tests) it does nothing. The
CLI installs a :class:`ServerTurnGate` for a queued run: before each call it
asks the run's lease whether to step aside. When it must, new calls stop at
the gate, the calls already in flight finish, the lease hands the server to
the run ahead and waits for it back, and then the calls go on where they
were. Calls are never cut off mid-answer.

Once a run has stepped aside it never calls the server without the turn:

- a cancel or the time limit while it waits ends the waiting call with
  :class:`ServerTurnStopped`; the run keeps its place, so a later call
  (the next dimension's slice) waits for the turn again;
- a line that cannot be used ends it with :class:`ServerTurnLost`, a fatal
  provider error, which stops the run and keeps what it already read.

The gate is per process: the subagent pool's agents are threads of the run.
"""
from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Protocol, TypeVar

from quodeq.analysis._process import AnalysisError
from quodeq.analysis.errors import FatalProviderError
from quodeq.core.observability import NULL_LOG, LogSink
from quodeq.shared import cancellation

_T = TypeVar("_T")


class ServerTurnStopped(AnalysisError):
    """Cancelled or out of time while waiting for the server back: the call is not made."""


class ServerTurnLost(FatalProviderError):
    """The run stepped aside and could not get the server back: it stops instead of sharing it."""


class ServerLeasePort(Protocol):
    """What the gate needs from the run's place in the line (``services.model_server_queue.ServerLease``)."""

    @property
    def held(self) -> bool:
        """True while the run holds the server."""
        ...

    def should_yield(self) -> bool:
        """True when the run must step aside before its next call."""
        ...

    def yield_turn(self, stop: Callable[[], bool] | None = None) -> bool:
        """Hand the server on and wait for it back; False when *stop* ended the wait."""
        ...

    def resume(self, stop: Callable[[], bool] | None = None) -> bool:
        """Wait for the server back after a stopped wait; False when *stop* ended it again."""
        ...


class ServerTurnGate:
    """Lets model calls through, and drains them to step aside when the lease says so."""

    def __init__(
        self, lease: ServerLeasePort, log: LogSink = NULL_LOG, *, stop: Callable[[], bool] | None = None,
    ) -> None:
        self._lease = lease
        self._log = log
        self._stop = stop or cancellation.is_cancelled
        self._cond = threading.Condition()
        self._in_flight = 0
        self._pausing = False
        self._lost: str | None = None

    def _enter(self) -> None:
        with self._cond:
            while self._pausing:
                self._cond.wait()
            if self._lost is not None:
                raise ServerTurnLost(self._lost)
            if self._lease.held and not self._lease.should_yield():
                self._in_flight += 1
                return
            self._pausing = True
            try:
                while self._in_flight:
                    self._cond.wait()
            except BaseException:  # SystemExit from the signal handler: never leave the gate shut
                self._pausing = False
                self._cond.notify_all()
                raise
        back = False
        try:
            back = self._lease.yield_turn(self._stop) if self._lease.held else self._lease.resume(self._stop)
        except OSError as exc:
            self._lost = f"Lost the turn on the model server, stopping the run so it never shares it: {exc}"
            self._log.warning(self._lost)
        finally:
            with self._cond:
                self._pausing = False
                self._in_flight += int(back)
                self._cond.notify_all()
        if self._lost is not None:
            raise ServerTurnLost(self._lost)
        if not back:
            raise ServerTurnStopped("Stopped waiting for the model server: the run was cancelled or ran out of time")

    def _exit(self) -> None:
        with self._cond:
            self._in_flight -= 1
            self._cond.notify_all()

    @contextmanager
    def turn(self) -> Iterator[None]:
        """Hold one model call's place; may first wait out a step-aside."""
        self._enter()
        try:
            yield
        finally:
            self._exit()


_gate: ServerTurnGate | None = None


def install_server_gate(gate: ServerTurnGate | None) -> None:
    """Route this process's model calls through *gate* (None removes it)."""
    global _gate  # noqa: PLW0603 — one gate per process, like shared.cancellation
    _gate = gate


@contextmanager
def server_turn() -> Iterator[None]:
    """Wrap one model call: a no-op unless a gate is installed."""
    gate = _gate
    if gate is None:
        yield
        return
    with gate.turn():
        yield


def in_server_turn(call: Callable[..., _T], *args: object) -> _T:
    """``call(*args)`` as one model call inside :func:`server_turn`."""
    with server_turn():
        return call(*args)
