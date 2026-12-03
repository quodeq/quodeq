"""The log stream of a done run that left files unread ends on ``incomplete``."""
from __future__ import annotations

import json
from pathlib import Path

from quodeq.api.app import create_app
from quodeq.core.types.job import JobSnapshot
from quodeq.services.filesystem import FilesystemActionProvider


class _OneJob:
    """In-memory JobManager stand-in holding one internal job."""

    def __init__(self, snapshot: JobSnapshot) -> None:
        self._snapshot = snapshot

    def get_job(self, job_id: str) -> JobSnapshot | None:
        return self._snapshot if job_id == self._snapshot.job_id else None

    def __getattr__(self, name: str):
        raise AttributeError(name)


def _done_frame(tmp_path: Path, job_status: str, **status: object) -> str:
    run_dir = tmp_path / "reports" / "proj" / "run-1"
    run_dir.mkdir(parents=True)
    (run_dir / "run.log").write_text("hello\n", encoding="utf-8")
    (run_dir / "status.json").write_text(json.dumps({"state": "done", **status}), encoding="utf-8")
    snapshot = JobSnapshot(job_id="job-1", status=job_status, output_project="proj", output_run_id="run-1")
    provider = FilesystemActionProvider(
        job_manager=_OneJob(snapshot), index_db_path=tmp_path / "index.db", reports_root=tmp_path / "reports",
    )
    body = create_app(provider=provider).test_client().get("/api/jobs/job-1/logs/stream").get_data(as_text=True)
    return body.split("event: done\ndata: ", 1)[1].split("\n", 1)[0]


def test_a_done_run_with_a_reason_ends_incomplete(tmp_path: Path) -> None:
    assert _done_frame(tmp_path, "done", incomplete_reason="time_limit") == "incomplete"


def test_a_done_run_that_read_everything_ends_done(tmp_path: Path) -> None:
    assert _done_frame(tmp_path, "done") == "done"


def test_a_cancelled_job_keeps_its_status(tmp_path: Path) -> None:
    assert _done_frame(tmp_path, "cancelled", incomplete_reason="time_limit") == "cancelled"
