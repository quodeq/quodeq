"""queue_wait: where a waiting run stands in the model-server line, and its status.json form."""
from __future__ import annotations

from quodeq.core.run.queue_wait import QueueHolderInfo, queue_wait, queue_wait_to_dict
from quodeq.core.run.server_queue import QueueClass, QueueRequest, QueueState, enqueue, try_acquire

_KEY = "http://localhost:11434"


def _line() -> QueueState:
    """An exclusive run holds the server; a manual run and then ``me`` (automated) wait."""
    state = enqueue(QueueState(), QueueRequest("exp", pid=11, exclusive=True, label="run exp-1"), "t0")
    state = try_acquire(state, "exp", "t0") or state
    state = enqueue(state, QueueRequest("me", pid=12, queue_class=QueueClass.AUTOMATED), "t1")
    return enqueue(state, QueueRequest("man", pid=13), "t2")


def test_counts_the_runs_that_go_first_and_names_the_holder():
    wait = queue_wait(_line(), "me", server=_KEY, aside=False, since="t1")
    assert wait.ahead == 1  # the manual run goes before an automated one
    assert wait.holder == QueueHolderInfo(label="run exp-1", pid=11, exclusive=True, since="t0")
    assert (wait.server, wait.aside, wait.since) == (_KEY, False, "t1")


def test_the_next_in_line_has_nobody_ahead():
    assert queue_wait(_line(), "man", server=_KEY, aside=True, since="t2").ahead == 0


def test_the_dict_form_leaves_out_a_missing_holder():
    state = enqueue(QueueState(), QueueRequest("me", pid=12), "t1")
    out = queue_wait_to_dict(queue_wait(state, "me", server=_KEY, aside=False, since="t1"))
    assert out == {"server": _KEY, "ahead": 0, "aside": False, "since": "t1"}


def test_the_dict_form_carries_the_holder():
    out = queue_wait_to_dict(queue_wait(_line(), "me", server=_KEY, aside=False, since="t1"))
    assert out["holder"] == {"label": "run exp-1", "pid": 11, "exclusive": True, "since": "t0"}
