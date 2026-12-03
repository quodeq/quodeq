"""status.json carries queue_wait only while a run that is not finished waits for the model server."""
from __future__ import annotations

from pathlib import Path

from quodeq.core.run.queue_wait import QueueHolderInfo, QueueWait
from quodeq.data.fs.run_status_store import RunState, RunStatus, read_status, write_status

_WAIT = QueueWait(
    server="http://localhost:11434", ahead=2, aside=False, since="2026-12-03T19:00:00+00:00",
    holder=QueueHolderInfo(label="run exp-1", pid=11, exclusive=True, since="2026-12-03T18:00:00+00:00"),
)


def _written(tmp_path: Path, state: RunState, wait: QueueWait | None) -> dict:
    write_status(tmp_path, RunStatus(state=state, job_id="j", started_at="s", dimensions=[], queue_wait=wait))
    return read_status(tmp_path) or {}


def test_a_waiting_run_carries_the_block(tmp_path: Path) -> None:
    block = _written(tmp_path, RunState.RUNNING, _WAIT)["queue_wait"]
    assert block["ahead"] == 2 and block["holder"]["label"] == "run exp-1"


def test_a_run_that_is_not_waiting_has_no_key(tmp_path: Path) -> None:
    assert "queue_wait" not in _written(tmp_path, RunState.RUNNING, None)


def test_a_finished_run_never_carries_the_block(tmp_path: Path) -> None:
    assert "queue_wait" not in _written(tmp_path, RunState.FAILED, _WAIT)
