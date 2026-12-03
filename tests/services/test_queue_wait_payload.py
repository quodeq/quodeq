"""A waiting run's queue_wait reaches the job payload: from the marker stream and from status.json."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from quodeq.core.run.queue_wait import QueueWait, queue_wait_from_dict
from quodeq.data.fs.run_status_store import RunState, RunStatus, write_status
from quodeq.services.filesystem import EvaluationsIndex
from quodeq.services.jobs import InMemoryJobStore, Job, JobManager
from quodeq.shared.constants import CC_MARKER_KEY, CC_PHASE_QUEUE_WAIT
from quodeq.shared.serialization import to_camel_dict

_BLOCK = {
    "server": "http://localhost:11434", "ahead": 2, "aside": False, "since": "s",
    "holder": {"label": "run r0", "pid": 11, "exclusive": True, "since": "s0"},
}


def _job(status: str = "running") -> Job:
    return Job(
        job_id="j1", status=status, command=["quodeq"],
        started_at=datetime.now(timezone.utc).isoformat(), ended_at=None, exit_code=None,
    )


def _apply(job: Job, wait: object) -> None:
    line = json.dumps({CC_MARKER_KEY: CC_PHASE_QUEUE_WAIT, "wait": wait})
    JobManager(job_store=InMemoryJobStore())._apply_marker(job, line)


def test_the_marker_sets_and_clears_the_jobs_wait():
    job = _job()
    _apply(job, _BLOCK)
    payload = to_camel_dict(job.to_dict())
    assert payload["queueWait"]["holder"]["label"] == "run r0" and payload["queueWait"]["ahead"] == 2
    _apply(job, None)
    assert "queueWait" not in to_camel_dict(job.to_dict())


def test_a_job_that_never_waited_or_has_ended_has_no_key():
    assert "queueWait" not in to_camel_dict(_job().to_dict())
    ended = _job("done")
    _apply(ended, _BLOCK)
    assert "queueWait" not in to_camel_dict(ended.to_dict())


def _external_snapshot(tmp_path: Path, wait: QueueWait | None):
    reports = tmp_path / "reports"
    run_dir = reports / "p" / "r1"
    run_dir.mkdir(parents=True)
    write_status(run_dir, RunStatus(
        state=RunState.RUNNING, job_id="ext-r1", started_at="2026-12-03T19:00:00+00:00",
        dimensions=["security"], queue_wait=wait,
    ))
    jobs = JobManager(job_store=InMemoryJobStore(), reports_root=reports)
    index = EvaluationsIndex(jobs=jobs, index_db_path=tmp_path / "index.db", reports_root=reports)
    return index.get_status("ext-r1", reports_dir=reports)


def test_a_waiting_cli_run_reads_its_wait_from_status_json(tmp_path: Path):
    wait = queue_wait_from_dict(_BLOCK)
    snapshot = _external_snapshot(tmp_path, wait)
    assert snapshot is not None and snapshot.queue_wait == wait


def test_a_cli_run_that_is_not_waiting_has_no_key(tmp_path: Path):
    snapshot = _external_snapshot(tmp_path, None)
    assert snapshot is not None and "queueWait" not in to_camel_dict(snapshot)


def test_an_unreadable_block_reads_as_no_wait():
    assert queue_wait_from_dict({"ahead": 1}) is None  # no server
    assert queue_wait_from_dict("bogus") is None
    assert queue_wait_from_dict({**_BLOCK, "ahead": float("inf")}) is None


def test_a_bad_holder_keeps_the_rest_of_the_wait():
    wait = queue_wait_from_dict({**_BLOCK, "holder": {"label": "x"}, "ahead": -3})
    assert wait == QueueWait(server="http://localhost:11434", ahead=0, aside=False, since="s", holder=None)


def test_a_cli_run_that_has_ended_never_reads_as_waiting(tmp_path: Path):
    """A stale block (a run killed while it waited) shows nothing once the index says it ended."""
    reports = tmp_path / "reports"
    run_dir = reports / "p" / "r1"
    run_dir.mkdir(parents=True)
    write_status(run_dir, RunStatus(
        state=RunState.RUNNING, job_id="ext-r1", started_at="2026-12-03T19:00:00+00:00",
        dimensions=["security"], queue_wait=queue_wait_from_dict(_BLOCK),
    ))
    status = json.loads((run_dir / "status.json").read_text(encoding="utf-8"))
    (run_dir / "status.json").write_text(json.dumps({**status, "state": "failed"}), encoding="utf-8")
    jobs = JobManager(job_store=InMemoryJobStore(), reports_root=reports)
    index = EvaluationsIndex(jobs=jobs, index_db_path=tmp_path / "index.db", reports_root=reports)
    snapshot = index.get_status("ext-r1", reports_dir=reports)
    assert snapshot is not None and snapshot.status == "failed" and snapshot.queue_wait is None
