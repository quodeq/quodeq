"""ServerLease: waiting, timeout, yield and the stats it records, driven by a fake clock."""
from __future__ import annotations

from collections.abc import Callable

import pytest

from quodeq.core.run.server_queue import (
    QueueClass, QueueRequest, QueueState, enqueue, release, try_acquire,
)
from quodeq.core.run.server_queue_policy import QueueStats
from quodeq.services.model_server_queue import (
    MAX_FAILED_POLLS, ServerLease, ServerQueueTimeout, ServerQueueUnavailable,
)

_KEY = "http://localhost:11434"


class _MemoryStore:
    key = _KEY

    def __init__(self) -> None:
        self.state = QueueState()

    def transact(self, change: Callable[[QueueState], QueueState]) -> QueueState:
        self.state = change(self.state)
        return self.state


class _FakeClock:
    """Each sleep advances time and runs the next scripted event (another process acting)."""

    def __init__(self, events: list[Callable[[], None]] | None = None) -> None:
        self.t = 0.0
        self.events = list(events or [])
        self.sleeps = 0

    def monotonic(self) -> float:
        return self.t

    def now_iso(self) -> str:
        return f"t+{self.t:g}"

    def sleep(self, seconds: float) -> None:
        self.sleeps += 1
        self.t += seconds
        if self.events:
            self.events.pop(0)()


def _lease(store, token, cls=QueueClass.MANUAL, *, exclusive=False, clock=None, pid=1):
    stats = QueueStats(server=_KEY, queue_class=cls, exclusive=exclusive)
    request = QueueRequest(token, pid=pid, queue_class=cls, exclusive=exclusive)
    return ServerLease(store, request, stats, clock=clock or _FakeClock(), poll_s=5.0)


def _hold(store, token, cls=QueueClass.MANUAL, *, exclusive=False):
    store.state = try_acquire(
        enqueue(store.state, QueueRequest(token, pid=99, queue_class=cls, exclusive=exclusive), "t0"), token, "t0",
    )


def test_free_server_is_taken_at_once():
    store = _MemoryStore()
    lease = _lease(store, "me")
    lease.wait_turn(timeout_s=10)
    assert lease.held and lease.stats.waited_s == 0
    lease.release()
    assert store.state.holder is None and not lease.held


def test_waits_until_the_holder_lets_go_and_counts_the_wait():
    store = _MemoryStore()
    _hold(store, "other")
    clock = _FakeClock([lambda: None, lambda: setattr(store, "state", release(store.state, "other"))])
    lease = _lease(store, "me", clock=clock)
    lease.wait_turn(timeout_s=None)
    assert lease.held and lease.stats.waited_s == 10.0 and clock.sleeps == 2


def test_gives_up_after_the_timeout_and_leaves_the_line():
    store = _MemoryStore()
    _hold(store, "other")
    lease = _lease(store, "me")
    with pytest.raises(ServerQueueTimeout, match="Gave up after waiting 15s"):
        lease.wait_turn(timeout_s=15)
    assert store.state.waiting == () and lease.stats.waited_s == 15.0


def test_exclusive_waits_for_runs_already_in_line():
    store = _MemoryStore()
    _hold(store, "h")
    store.state = enqueue(store.state, QueueRequest("early", pid=98, queue_class=QueueClass.AUTOMATED), "t0")
    clock = _FakeClock()
    excl = _lease(store, "x", exclusive=True, clock=clock)

    def free_holder():
        store.state = release(store.state, "h")

    def early_takes_and_ends():
        store.state = try_acquire(store.state, "early", "t")
        store.state = release(store.state, "early")

    clock.events = [free_holder, early_takes_and_ends]
    excl.wait_turn(timeout_s=None)
    assert excl.held and excl.stats.waited_s == 10.0


def test_automated_holder_yields_to_manual_and_records_it():
    store = _MemoryStore()
    clock = _FakeClock()
    auto = _lease(store, "auto", QueueClass.AUTOMATED, clock=clock)
    auto.wait_turn(timeout_s=None)
    assert not auto.should_yield()
    store.state = enqueue(store.state, QueueRequest("man", pid=7), "t1")
    assert auto.should_yield()

    def manual_runs_and_ends():
        store.state = try_acquire(store.state, "man", "t")
        store.state = release(store.state, "man")

    clock.events = [lambda: None, manual_runs_and_ends]
    auto.yield_turn()
    assert auto.held and auto.stats.yielded_s == 10.0
    assert auto.stats.yield_intervals == [("t+0", "t+10")]
    assert auto.stats.waited_behind == 1


def test_manual_holder_never_yields():
    store = _MemoryStore()
    lease = _lease(store, "m")
    lease.wait_turn(timeout_s=None)
    store.state = enqueue(store.state, QueueRequest("m2", pid=3), "t1")
    assert not lease.should_yield()
    lease.release()
    assert lease.stats.waited_behind == 1


def test_should_yield_is_false_when_not_holding():
    assert not _lease(_MemoryStore(), "idle", QueueClass.AUTOMATED).should_yield()


class _FlakyStore(_MemoryStore):
    """Refuses the first *failures* changes, like a lock budget running out."""

    def __init__(self, failures: int) -> None:
        super().__init__()
        self.failures = failures

    def transact(self, change):
        if self.failures:
            self.failures -= 1
            raise TimeoutError("lock budget exhausted")
        return super().transact(change)


def test_a_failed_poll_is_tried_again():
    store = _FlakyStore(failures=2)
    clock = _FakeClock()
    lease = _lease(store, "me", clock=clock)
    lease.wait_turn(timeout_s=None)
    assert lease.held and clock.sleeps == 2


def test_failing_polls_in_a_row_give_up():
    store = _FlakyStore(failures=MAX_FAILED_POLLS + 5)
    lease = _lease(store, "me")
    with pytest.raises(ServerQueueUnavailable, match="lock budget exhausted"):
        lease.wait_turn(timeout_s=None)
    assert not lease.held


def _holding_auto_with_manual_waiting(store, clock):
    auto = _lease(store, "auto", QueueClass.AUTOMATED, clock=clock)
    auto.wait_turn(timeout_s=None)
    store.state = enqueue(store.state, QueueRequest("man", pid=7), "t1")
    return auto


def test_a_stopped_wait_keeps_the_place_and_resume_takes_the_turn_back():
    store = _MemoryStore()
    clock = _FakeClock()
    auto = _holding_auto_with_manual_waiting(store, clock)
    assert auto.yield_turn(stop=lambda: True) is False
    assert not auto.held and [e.token for e in store.state.waiting] == ["man", "auto"]
    assert auto.stats.yield_intervals == []  # the gap is still open
    store.state = release(try_acquire(store.state, "man", "t"), "man")
    assert auto.resume(stop=lambda: False) is True
    assert auto.held and len(auto.stats.yield_intervals) == 1


def test_a_run_that_ends_while_aside_records_the_gap():
    store = _MemoryStore()
    auto = _holding_auto_with_manual_waiting(store, _FakeClock())
    assert auto.yield_turn(stop=lambda: True) is False
    auto.release()
    assert len(auto.stats.yield_intervals) == 1 and store.state.waiting[0].token == "man"


def test_a_line_that_breaks_while_aside_raises_and_leaves_the_line():
    store = _FlakyStore(failures=0)
    clock = _FakeClock()
    auto = _holding_auto_with_manual_waiting(store, clock)
    clock.events = [lambda: setattr(store, "failures", MAX_FAILED_POLLS + 5)]
    with pytest.raises(ServerQueueUnavailable):
        auto.yield_turn(stop=lambda: False)
    assert not auto.held and auto.stats.outcome == "unavailable"
    assert len(auto.stats.yield_intervals) == 1


def test_a_step_aside_that_cannot_be_written_keeps_the_turn():
    store = _FlakyStore(failures=0)
    auto = _holding_auto_with_manual_waiting(store, _FakeClock())
    store.failures = 1
    assert auto.yield_turn() is True and auto.held and auto.stats.yield_intervals == []
