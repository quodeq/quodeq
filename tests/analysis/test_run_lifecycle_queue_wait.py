"""set_queue_wait shows a waiting run in status.json without touching its state or phase."""
from pathlib import Path

from quodeq.analysis.run_lifecycle import RunLifecycleContext
from quodeq.core.run.queue_wait import QueueWait
from quodeq.data.fs.run_status_store import read_status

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
