# tests/ci/test_terminal_stream_e2e.py
"""End-to-end: run a tiny CLI evaluation, verify run.log is written."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from tests._quodeq_cli import checkout_env, quodeq_command

pytestmark = pytest.mark.timeout(180)


@pytest.mark.integration
def test_cli_writes_run_log(tmp_path: Path) -> None:
    # Seed a minimal project.
    src = tmp_path / "src"
    src.mkdir()
    (src / "hello.py").write_text("def f(): return 1\n")
    reports = tmp_path / "reports"
    reports.mkdir()
    quodeq_dir = tmp_path / "quodeq"

    env = checkout_env(tmp_path / "home", {
        **os.environ,
        "QUODEQ_DIR": str(quodeq_dir),
        "QUODEQ_EVALUATIONS_DIR": str(reports),
        "QUODEQ_DRY_RUN": "1",  # dry-run keeps the test fast and offline
    })
    proc = subprocess.run(
        quodeq_command("evaluate", str(src), "--dry-run", "-d", "security"),
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, f"CLI failed:\nstdout: {proc.stdout}\nstderr: {proc.stderr}"

    # A dry run's last stdout line names its settings.json, which sits in the run folder
    # (under <QUODEQ_DIR>/dry-runs, never among the evaluations).
    reported = json.loads(proc.stdout.strip().splitlines()[-1])
    run_dir = Path(reported["settings_path"]).parent
    assert run_dir.resolve().is_relative_to(quodeq_dir.resolve()), run_dir
    assert not any(reports.iterdir()), "a dry run wrote among the evaluations"

    log_path = run_dir / "run.log"
    assert log_path.exists(), f"run.log missing in {run_dir}"
    contents = log_path.read_text()
    # A dry-run still emits the "Starting evaluation..." banner via log_info.
    assert "Starting evaluation" in contents or "Dimensions:" in contents
