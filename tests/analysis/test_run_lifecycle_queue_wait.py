"""set_queue_wait shows a waiting run in status.json without touching its state or phase."""
import signal
from pathlib import Path

import pytest

from quodeq.analysis.run_lifecycle import RunLifecycleContext
from quodeq.core.run.queue_wait import QueueWait
from quodeq.core.run.server_queue import QueueClass, QueueRequest
from quodeq.core.run.server_queue_policy import QueueStats
from quodeq.core.run.state import RunState
from quodeq.data.fs.run_status_store import read_status
from quodeq.services.model_server_queue import LeaseSinks, ServerLease
from tests.services.test_model_server_queue import _KEY, _FakeClock, _hold, _MemoryStore

_WAIT = QueueWait(server="http://localhost:11434", ahead=1, aside=True, since="2026-12-03T19:00:00+00:00")


def test_a_wait_shows_and_clears_while_the_run_stays_running(tmp_path: Path) -> None:
    with RunLifecycleContext(run_dir=tmp_path, job_id="j1", dimensions=["a"]) as lifecycle:
        lifecycle.set_phase("analyzing")
        lifecycle.set_queue_wait(_WAIT)
        data = read_status(tmp_path) or {}
        assert (data["state"], data["phase"], data["queue_wait"]["aside"]) == ("running", "analyzing", True)
        lifecycle.set_queue_wait(None)
        assert "queue_wait" not in (read_status(tmp_path) or {})


def test_a_run_that_ends_while_waiting_leaves_no_wait_behind(tmp_path: Path) -> None:
    with RunLifecycleContext(run_dir=tmp_path, job_id="j1", dimensions=["a"]) as lifecycle:
        lifecycle.set_queue_wait(_WAIT)
    data = read_status(tmp_path) or {}
    assert data["state"] == "done" and "queue_wait" not in data


def test_a_cancel_while_waiting_keeps_the_cancelled_status_when_the_lease_leaves(tmp_path: Path) -> None:
    store = _MemoryStore()
    _hold(store, "other")
    with pytest.raises(SystemExit):
        with RunLifecycleContext(run_dir=tmp_path, job_id="j1", dimensions=["a"]) as lifecycle:
            clock = _FakeClock([lambda: None, lambda: lifecycle._handle_signal(signal.SIGTERM, None)])
            lease = ServerLease(
                store, QueueRequest("me", pid=1), QueueStats(server=_KEY, queue_class=QueueClass.MANUAL, exclusive=False),
                clock=clock, poll_s=5.0, sinks=LeaseSinks(on_wait=lifecycle.set_queue_wait),
            )
            try:
                lease.wait_turn(timeout_s=None)
            except SystemExit:
                cancelled = read_status(tmp_path) or {}
                lease.release()  # what model_server_turn does on the way out: clears the wait
                raise
    after = read_status(tmp_path) or {}
    assert cancelled["state"] == after["state"] == "cancelled"
    assert after["exit_reason"] == cancelled["exit_reason"] is not None
    assert "queue_wait" not in after and not store.state.waiting


def test_nothing_writes_a_running_status_over_a_terminal_one(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        with RunLifecycleContext(run_dir=tmp_path, job_id="j1", dimensions=["a"]) as lifecycle:
            lifecycle._handle_signal(signal.SIGTERM, None)
    lifecycle._write(RunState.RUNNING)  # a late write from another thread, after the cancel
    assert (read_status(tmp_path) or {})["state"] == "cancelled"
