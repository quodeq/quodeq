"""End-to-end: what the DB-backed /api/evaluations response shows of CLI runs."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from tests._quodeq_cli import checkout_env, quodeq_command

pytestmark = pytest.mark.timeout(180)


@pytest.mark.integration
def test_cli_dry_run_stays_out_of_the_index(tmp_path: Path, monkeypatch) -> None:
    """A dry run evaluates nothing: it never shows up as an evaluation."""
    src = tmp_path / "src"
    src.mkdir()
    (src / "hello.py").write_text("def f(): return 1\n")
    reports = tmp_path / "reports"
    reports.mkdir()

    env = checkout_env(tmp_path / "home", {
        **os.environ,
        "QUODEQ_EVALUATIONS_DIR": str(reports),
        "QUODEQ_INDEX_DB_PATH": str(tmp_path / "idx.db"),
        "QUODEQ_DIR": str(tmp_path / "quodeq"),
    })
    proc = subprocess.run(
        quodeq_command("evaluate", str(src), "--dry-run", "-d", "security", "-o", str(reports)),
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, f"CLI failed: {proc.stderr}"

    monkeypatch.setenv("QUODEQ_EVALUATIONS_DIR", str(reports))
    monkeypatch.setenv("QUODEQ_INDEX_DB_PATH", str(tmp_path / "idx.db"))
    from quodeq.api.app import create_app
    app = create_app()
    client = app.test_client()
    resp = client.get("/api/evaluations")
    assert resp.status_code == 200
    data = resp.get_json()
    assert [j for j in (data or []) if j.get("jobId", "").startswith("ext-")] == []
    assert list((tmp_path / "quodeq" / "dry-runs").rglob("settings.json"))


@pytest.mark.integration
def test_legacy_run_appears_as_cancelled(tmp_path: Path, monkeypatch) -> None:
    """A legacy run dir (no status.json, no .pid) shows up as cancelled."""
    reports = tmp_path / "reports"
    run = reports / "p" / "legacy-run"
    (run / "evidence").mkdir(parents=True)
    (run / "evidence" / "manifest.json").write_text("{}")

    monkeypatch.setenv("QUODEQ_EVALUATIONS_DIR", str(reports))
    monkeypatch.setenv("QUODEQ_INDEX_DB_PATH", str(tmp_path / "idx.db"))
    from quodeq.api.app import create_app
    app = create_app()
    client = app.test_client()
    resp = client.get("/api/evaluations")
    data = resp.get_json()
    legacy = [j for j in (data or []) if j.get("jobId") == "ext-legacy-run"]
    assert len(legacy) == 1
    assert legacy[0]["status"] == "cancelled"
