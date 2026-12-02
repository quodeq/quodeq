"""Between model calls, an automated run steps aside when a manual run waits for the server.

Every model call of a run goes through :func:`server_turn`. With no gate
installed (a CLI or cloud provider, a dry run, tests) it does nothing. The
CLI installs a :class:`ServerTurnGate` for a queued run: before each call it
asks the run's lease whether to step aside. When it must, new calls stop at
the gate, the calls already in flight finish, the lease hands the server to
the run ahead and waits for it back, and then the calls go on where they
were. Calls are never cut off mid-answer.

The gate is per process: the subagent pool's agents are threads of the run.
"""
from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Protocol, TypeVar

from quodeq.core.observability import NULL_LOG, LogSink

_T = TypeVar("_T")


class ServerLeasePort(Protocol):
    """What the gate needs from the run's place in the line (``services.model_server_queue.ServerLease``)."""

    def should_yield(self) -> bool:
        """True when the run must step aside before its next call."""
        ...

    def yield_turn(self) -> None:
        """Hand the server on and block until it is ours again."""
        ...


class ServerTurnGate:
    """Lets model calls through, and drains them to step aside when the lease says so."""

    def __init__(self, lease: ServerLeasePort, log: LogSink = NULL_LOG) -> None:
        self._lease = lease
        self._log = log
        self._cond = threading.Condition()
        self._in_flight = 0
        self._pausing = False

    def _enter(self) -> None:
        with self._cond:
            while self._pausing:
                self._cond.wait()
            if not self._lease.should_yield():
                self._in_flight += 1
                return
            self._pausing = True
            while self._in_flight:
                self._cond.wait()
        try:
            self._lease.yield_turn()
        except OSError as exc:
            self._log.warning(f"Could not step aside on the model server; carrying on: {exc}")
        finally:
            with self._cond:
                self._pausing = False
                self._in_flight += 1
                self._cond.notify_all()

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
