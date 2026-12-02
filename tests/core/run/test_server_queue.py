"""The model-server line: order, priority, exclusive barriers and stale entries."""
from __future__ import annotations

from quodeq.core.run.server_queue import (
    QueueClass, QueueRequest, QueueState, describe_wait, drop_dead, enqueue, next_in_line,
    ordered_waiting, release, state_from_dict, state_to_dict, try_acquire, waited_behind_count,
)

_T = "2026-12-02T10:00:00+00:00"
_M, _A = QueueClass.MANUAL, QueueClass.AUTOMATED


def _line(*specs: tuple[str, QueueClass, bool]) -> QueueState:
    state = QueueState()
    for i, (token, cls, excl) in enumerate(specs):
        state = enqueue(state, QueueRequest(token, pid=100 + i, queue_class=cls, exclusive=excl), _T)
    return state


def _tokens(state: QueueState) -> list[str]:
    return [e.token for e in ordered_waiting(state)]


def test_first_come_first_served_within_a_class():
    assert _tokens(_line(("a", _A, False), ("b", _A, False), ("c", _A, False))) == ["a", "b", "c"]


def test_manual_goes_before_automated_that_queued_earlier():
    assert _tokens(_line(("a1", _A, False), ("m1", _M, False), ("a2", _A, False), ("m2", _M, False))) == [
        "m1", "m2", "a1", "a2",
    ]


def test_exclusive_is_a_barrier_for_later_arrivals():
    state = _line(("a1", _A, False), ("x", _M, True), ("m_late", _M, False), ("a_late", _A, False))
    assert _tokens(state) == ["a1", "x", "m_late", "a_late"]


def test_acquire_only_on_your_turn_and_only_when_free():
    state = _line(("a", _A, False), ("m", _M, False))
    assert try_acquire(state, "a", _T) is None
    held = try_acquire(state, "m", _T)
    assert held is not None and held.holder.entry.token == "m"
    assert try_acquire(held, "a", _T) is None
    freed = release(held, "m")
    assert freed.holder is None and try_acquire(freed, "a", _T) is not None


def test_enqueue_twice_keeps_one_entry():
    state = _line(("a", _A, False))
    again = enqueue(state, QueueRequest("a", pid=1, queue_class=_A), _T)
    assert len(again.waiting) == 1


def test_waited_behind_counts_each_run_once():
    held = try_acquire(_line(("h", _M, False), ("w1", _A, False)), "h", _T)
    held = enqueue(held, QueueRequest("w2", pid=9, queue_class=_A), _T)
    held = enqueue(held, QueueRequest("w2", pid=9, queue_class=_A), _T)
    held = release(held, "w1")
    assert waited_behind_count(held, "h") == 2
    assert waited_behind_count(held, "w2") == 0


def test_drop_dead_removes_gone_holders_and_waiters():
    held = try_acquire(_line(("h", _M, False), ("w", _A, False), ("ok", _A, False)), "h", _T)
    dead = {held.holder.entry.pid, next(e.pid for e in held.waiting if e.token == "w")}
    cleaned = drop_dead(held, lambda pid: pid not in dead)
    assert cleaned.holder is None and [e.token for e in cleaned.waiting] == ["ok"]
    assert drop_dead(cleaned, lambda pid: True) is cleaned


def test_next_in_line_is_none_for_an_empty_line():
    assert next_in_line(QueueState()) is None


def test_describe_wait_names_the_holder_and_the_runs_ahead():
    state = try_acquire(_line(("h", _A, False)), "h", _T)
    state = enqueue(enqueue(state, QueueRequest("m1", pid=5), _T), QueueRequest("m2", pid=6), _T)
    text = describe_wait(state, "m2")
    assert "pid 100" in text and "automated" in text and "1 run(s) ahead" in text
    assert describe_wait(QueueState(), "z") == "free"


def test_file_form_round_trips_and_tolerates_damage():
    state = try_acquire(_line(("h", _M, True), ("w", _A, False)), "h", _T)
    assert state_from_dict(state_to_dict(state)) == state
    assert state_from_dict("garbage") == QueueState()
    damaged = state_from_dict({"holder": {"token": "x"}, "waiting": [{"pid": "?"}, 3], "next_seq": "no"})
    assert damaged == QueueState()


def test_next_seq_never_reuses_a_place_in_the_file():
    data = state_to_dict(_line(("a", _A, False), ("b", _A, False)))
    data["next_seq"] = 0
    restored = state_from_dict(data)
    late = enqueue(restored, QueueRequest("c", pid=7, queue_class=_A), _T)
    assert _tokens(late) == ["a", "b", "c"]
