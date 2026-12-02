"""The server-turn gate: no-op without a gate, drains in-flight calls before stepping aside."""
from __future__ import annotations

import threading

import pytest

from quodeq.analysis import server_turn as st

_WAIT_S = 10  # an upper bound on event waits; never a fixed sleep


class _Lease:
    def __init__(self) -> None:
        self.yield_now = False
        self.yields = 0
        self.in_yield = threading.Event()
        self.resume = threading.Event()

    def should_yield(self) -> bool:
        return self.yield_now

    def yield_turn(self) -> None:
        self.yields += 1
        self.yield_now = False
        self.in_yield.set()
        assert self.resume.wait(_WAIT_S)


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
    lease.resume.set()
    for t in (first, second, third):
        t.join(_WAIT_S)
    assert order == ["first call done", "next call ran", "next call ran"]
    assert lease.yields == 1


def test_a_failed_step_aside_lets_the_call_go_on():
    class _Broken(_Lease):
        def yield_turn(self) -> None:
            raise OSError("lock timed out")

    lease = _Broken()
    lease.yield_now = True
    st.install_server_gate(st.ServerTurnGate(lease))
    with st.server_turn():
        pass
    with st.server_turn():
        pass


def test_in_server_turn_returns_the_call_result():
    assert st.in_server_turn(lambda a, b: a + b, 2, 3) == 5
