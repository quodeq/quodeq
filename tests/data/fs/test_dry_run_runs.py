"""A dry run an older release wrote into the evaluations folder is skipped by
every run reader (list_runs, the run index, project_run_dirs) and never deleted."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from quodeq.core.run.job_status import external_job_id
from quodeq.data.fs.dry_run_runs import is_legacy_dry_run
from quodeq.data.fs.report_parser.runs import list_runs
from quodeq.data.fs.run_dirs import project_run_dirs
from quodeq.data.sqlite import run_index
from quodeq.data.sqlite.index_sync import upsert_from_status
from quodeq.shared.constants import DRY_RUN_LOG_MARK

_PROJECT = "proj"


def _run(root: Path, run_id: str, *, log: str, evidence: str = "") -> Path:
    """A finished run folder as releases before this change wrote it."""
    run_dir = root / _PROJECT / run_id
    (run_dir / "evidence").mkdir(parents=True)
    (run_dir / "evaluation").mkdir()
    (run_dir / "evidence" / "security_evidence.jsonl").write_text(evidence, encoding="utf-8")
    (run_dir / "evidence" / "manifest.json").write_text("{}", encoding="utf-8")
    (run_dir / "status.json").write_text(json.dumps({
        "schema_version": 2, "job_id": external_job_id(run_id), "state": "done",
        "started_at": "2026-12-01T10:00:00+00:00", "updated_at": "2026-12-01T10:00:00+00:00",
        "finalized_at": "2026-12-01T10:00:00+00:00", "dimensions": ["security"],
    }), encoding="utf-8")
    if log:
        (run_dir / "run.log").write_text(log, encoding="utf-8")
    return run_dir


def _dry(root: Path, run_id: str = "dry") -> Path:
    return _run(root, run_id, log=f"Starting evaluation...\n→ [1/1] {DRY_RUN_LOG_MARK} security\n")


def _real(root: Path, run_id: str = "real", **kw) -> Path:
    kw.setdefault("evidence", '{"type": "violation"}\n')
    return _run(root, run_id, log="Starting evaluation...\n→ [1/1] security\n", **kw)


def test_an_old_dry_run_is_recognised(tmp_path):
    assert is_legacy_dry_run(_dry(tmp_path))


@pytest.mark.parametrize("make", [
    lambda root: _real(root),
    lambda root: _real(root, evidence=""),  # a real run that found nothing
    lambda root: _run(root, "nolog", log=""),  # no run.log: never taken for a dry run
    lambda root: _run(root, "rows", log=f"{DRY_RUN_LOG_MARK} security\n", evidence="{}\n"),
], ids=["real", "real-no-findings", "no-run-log", "evidence-rows"])
def test_anything_else_is_not(tmp_path, make):
    assert not is_legacy_dry_run(make(tmp_path))


def test_readers_skip_it_and_keep_the_folder(tmp_path):
    dry, real = _dry(tmp_path), _real(tmp_path)
    assert [r.run_id for r in list_runs(tmp_path, _PROJECT)] == ["real"]
    assert project_run_dirs(tmp_path / _PROJECT) == [real]
    assert dry.is_dir() and (dry / "status.json").is_file()


def test_the_run_index_drops_a_row_an_older_sync_gave_it(tmp_path):
    dry, _real_dir = _dry(tmp_path), _real(tmp_path)
    db = run_index.open_index(tmp_path / "index.db")
    with db:
        upsert_from_status(db, dry, project_uuid=_PROJECT, run_id="dry")
    assert {r.run_id for r in run_index.list_runs(db, limit=None)} == {"dry"}

    run_index.sync_index(db, tmp_path)
    assert {r.run_id for r in run_index.list_runs(db, limit=None)} == {"real"}
    run_index.sync_project(db, tmp_path / _PROJECT, _PROJECT)
    assert {r.run_id for r in run_index.list_runs(db, limit=None)} == {"real"}
    assert dry.is_dir()
