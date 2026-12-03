"""ServerLease hands each change in its place in line to on_wait, and None once it holds the server."""
from __future__ import annotations

from quodeq.core.run.server_queue import QueueClass, QueueRequest, enqueue, release, try_acquire
from quodeq.core.run.server_queue_policy import QueueStats
from quodeq.services.model_server_queue import LeaseSinks, ServerLease
from tests.services.test_model_server_queue import _KEY, _FakeClock, _hold, _MemoryStore


def _lease(store, token, shown, cls=QueueClass.MANUAL, *, clock=None, on_wait=None):
    stats = QueueStats(server=_KEY, queue_class=cls, exclusive=False)
    return ServerLease(
        store, QueueRequest(token, pid=1, queue_class=cls), stats,
        clock=clock or _FakeClock(), poll_s=5.0, sinks=LeaseSinks(on_wait=on_wait or shown.append),
    )


def test_a_free_server_shows_no_wait():
    shown: list = []
    _lease(_MemoryStore(), "me", shown).wait_turn(timeout_s=None)
    assert shown == []


def test_a_wait_is_shown_once_per_change_and_cleared_on_the_turn():
    store = _MemoryStore()
    _hold(store, "other")
    shown: list = []
    clock = _FakeClock([lambda: None, lambda: setattr(store, "state", release(store.state, "other"))])
    _lease(store, "me", shown, clock=clock).wait_turn(timeout_s=None)
    assert len(shown) == 2 and shown[-1] is None  # two polls in line, one wait shown
    wait = shown[0]
    assert (wait.server, wait.ahead, wait.aside, wait.since) == (_KEY, 0, False, "t+0")
    assert wait.holder.pid == 99


def test_a_step_aside_is_shown_as_aside():
    store = _MemoryStore()
    shown: list = []
    clock = _FakeClock()
    auto = _lease(store, "auto", shown, QueueClass.AUTOMATED, clock=clock)
    auto.wait_turn(timeout_s=None)
    store.state = enqueue(store.state, QueueRequest("man", pid=7), "t1")

    def manual_runs_and_ends():
        store.state = release(try_acquire(store.state, "man", "t"), "man")

    clock.events = [manual_runs_and_ends]
    assert auto.yield_turn() is True
    assert [w is not None and w.aside for w in shown] == [True, False]


def test_a_run_that_leaves_the_line_while_waiting_clears_the_wait():
    store = _MemoryStore()
    _hold(store, "other")
    shown: list = []
    lease = _lease(store, "me", shown)
    assert lease.resume(stop=lambda: True) is False
    lease.release()
    assert shown[0] is not None and shown[-1] is None


def test_a_failure_to_show_never_stops_the_wait():
    store = _MemoryStore()
    _hold(store, "other")

    def broken(_wait):
        raise OSError("disk full")

    clock = _FakeClock([lambda: setattr(store, "state", release(store.state, "other"))])
    lease = _lease(store, "me", [], clock=clock, on_wait=broken)
    lease.wait_turn(timeout_s=None)
    assert lease.held


def test_a_yield_check_with_no_manual_run_waiting_shows_nothing():
    store = _MemoryStore()
    shown: list = []
    auto = _lease(store, "auto", shown, QueueClass.AUTOMATED)
    auto.wait_turn(timeout_s=None)
    store.state = enqueue(store.state, QueueRequest("later", pid=8, queue_class=QueueClass.AUTOMATED), "t1")
    assert auto.should_yield() is False
    assert shown == [] and auto.held
