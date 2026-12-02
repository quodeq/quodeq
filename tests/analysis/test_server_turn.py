"""The server-turn gate: drains in-flight calls before stepping aside, never calls without the turn."""
from __future__ import annotations

import threading
from collections.abc import Callable

import pytest

from quodeq.analysis import server_turn as st
from quodeq.core.run.server_queue import (
    QueueClass, QueueRequest, QueueState, enqueue, release, try_acquire,
)
from quodeq.core.run.server_queue_policy import QueueStats
from quodeq.services.model_server_queue import MAX_FAILED_POLLS, ServerLease

_WAIT_S = 10  # an upper bound on event waits; never a fixed sleep


class _Lease:
    held = True

    def __init__(self) -> None:
        self.yield_now = False
        self.yields = 0
        self.in_yield = threading.Event()
        self.resume_now = threading.Event()

    def should_yield(self) -> bool:
        return self.yield_now

    def yield_turn(self, stop=None) -> bool:
        self.yields += 1
        self.yield_now = False
        self.in_yield.set()
        assert self.resume_now.wait(_WAIT_S)
        return True

    def resume(self, stop=None) -> bool:
        return True


@pytest.fixture(autouse=True)
def _no_gate_after():
    yield
    st.install_server_gate(None)


def test_without_a_gate_calls_pass_straight_through():
    with st.server_turn():
        pass


def test_step_aside_waits_for_calls_in_flight_and_blocks_new_ones():
    lease = _Lease()
    gate = st.ServerTurnGate(lease)
    st.install_server_gate(gate)
    in_call = threading.Event()
    finish_call = threading.Event()
    order: list[str] = []

    def long_call():
        with st.server_turn():
            in_call.set()
            assert finish_call.wait(_WAIT_S)
            order.append("first call done")

    def next_call():
        with st.server_turn():
            order.append("next call ran")

    first = threading.Thread(target=long_call)
    first.start()
    assert in_call.wait(_WAIT_S)
    lease.yield_now = True
    second = threading.Thread(target=next_call)
    second.start()
    assert not lease.in_yield.wait(0.05)  # bounded probe: the call in flight holds the step-aside
    finish_call.set()
    assert lease.in_yield.wait(_WAIT_S)
    third = threading.Thread(target=next_call)
    third.start()
    lease.resume_now.set()
    for t in (first, second, third):
        t.join(_WAIT_S)
    assert order == ["first call done", "next call ran", "next call ran"]
    assert lease.yields == 1


class _Store:
    """The line in memory; ``failing`` makes every change fail, like a lock that never comes."""

    key = "http://localhost:11434"

    def __init__(self) -> None:
        self.state = QueueState()
        self.failing = False

    def transact(self, change: Callable[[QueueState], QueueState]) -> QueueState:
        if self.failing:
            raise TimeoutError("lock budget exhausted")
        self.state = change(self.state)
        return self.state


class _Clock:
    """Each sleep runs *on_sleep* (another process acting) and moves time on."""

    def __init__(self, on_sleep: Callable[[], None] = lambda: None) -> None:
        self.t = 0.0
        self.on_sleep = on_sleep

    def monotonic(self) -> float:
        return self.t

    def now_iso(self) -> str:
        return f"t+{self.t:g}"

    def sleep(self, seconds: float) -> None:
        self.t += seconds
        self.on_sleep()


def _automated_holder(store: _Store, clock: _Clock) -> ServerLease:
    stats = QueueStats(server=store.key, queue_class=QueueClass.AUTOMATED, exclusive=False)
    lease = ServerLease(store, QueueRequest("auto", pid=1, queue_class=QueueClass.AUTOMATED), stats,
                        clock=clock, poll_s=2.0)
    lease.wait_turn(timeout_s=None)
    store.state = enqueue(store.state, QueueRequest("manual", pid=2), "t")  # a manual run arrives
    return lease


def test_a_lost_turn_stops_the_run_and_never_calls_the_server():
    store = _Store()
    clock = _Clock()
    lease = _automated_holder(store, clock)
    clock.on_sleep = lambda: setattr(store, "failing", True)  # the line breaks once we stepped aside
    st.install_server_gate(st.ServerTurnGate(lease, stop=lambda: False))
    calls = []
    for _ in range(2):
        with pytest.raises(st.ServerTurnLost, match="lock budget exhausted"):
            st.in_server_turn(calls.append, "call")
    assert calls == [] and not lease.held
    assert len(lease.stats.yield_intervals) == 1 and lease.stats.outcome == "unavailable"
    assert clock.t == 2.0 * MAX_FAILED_POLLS  # gave up after the bounded failed polls, no more


def test_a_cancel_while_aside_stops_the_call_and_keeps_the_place():
    store = _Store()
    lease = _automated_holder(store, _Clock())
    cancelled = threading.Event()
    lease._clock.on_sleep = cancelled.set  # cancelled while the manual run holds the server
    st.install_server_gate(st.ServerTurnGate(lease, stop=cancelled.is_set))
    calls = []
    with pytest.raises(st.ServerTurnStopped):
        st.in_server_turn(calls.append, "call")
    assert calls == [] and not lease.held
    assert [e.token for e in store.state.waiting] == ["manual", "auto"]  # still in line, behind the manual run
    store.state = release(try_acquire(store.state, "manual", "t"), "manual")  # the manual run ends
    cancelled.clear()  # the next dimension's slice: time again
    st.in_server_turn(calls.append, "call")
    assert calls == ["call"] and lease.held and len(lease.stats.yield_intervals) == 1


def test_a_stop_while_aside_releases_the_calls_queued_behind_it():
    stop = threading.Event()

    class _Waiting(_Lease):
        def yield_turn(self, stop_fn=None) -> bool:
            self.in_yield.set()
            while not stop_fn():
                stop.wait(0.01)
            type(self).held = False
            return False

        def resume(self, stop_fn=None) -> bool:
            return not stop_fn()

    lease = _Waiting()
    lease.yield_now = True
    st.install_server_gate(st.ServerTurnGate(lease, stop=stop.is_set))
    outcomes: list[str] = []

    def call():
        try:
            st.in_server_turn(lambda: outcomes.append("called"))
        except st.ServerTurnStopped:
            outcomes.append("stopped")

    threads = [threading.Thread(target=call) for _ in range(3)]
    threads[0].start()
    assert lease.in_yield.wait(_WAIT_S)
    for t in threads[1:]:
        t.start()
    stop.set()  # Ctrl+C: the signal handler cancels the run
    for t in threads:
        t.join(_WAIT_S)
        assert not t.is_alive()
    assert outcomes == ["stopped"] * 3


def test_an_exit_while_draining_reopens_the_gate():
    lease = _Lease()
    gate = st.ServerTurnGate(lease)
    st.install_server_gate(gate)
    gate._in_flight = 1  # one call on another thread
    lease.yield_now = True
    real_wait = gate._cond.wait

    def interrupted(timeout=None):
        raise SystemExit(130)

    gate._cond.wait = interrupted
    with pytest.raises(SystemExit):
        st.in_server_turn(lambda: None)
    gate._cond.wait = real_wait
    gate._in_flight = 0
    lease.yield_now = False
    assert st.in_server_turn(lambda: "next") == "next"  # not stuck behind a shut gate


def test_in_server_turn_returns_the_call_result():
    assert st.in_server_turn(lambda a, b: a + b, 2, 3) == 5
