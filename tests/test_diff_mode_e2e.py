"""End-to-end smoke test for PR diff mode via the CLI.

Exercises the full ``quodeq evaluate . --diff-from <ref> --dry-run``
flow against a real ephemeral git repo. The --dry-run flag skips AI calls
but still runs the whole pipeline: diff resolution, source file listing,
evidence writing, lifecycle. The assertions pin the behaviors that
define PR diff mode: evidence is produced, evaluation reports are not,
and the --incremental / --diff-from mutex is enforced at the process
boundary (not just at the argparse layer).
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from tests._quodeq_cli import checkout_env, quodeq_command
from tests._timeouts import budget


def _run(cmd: list[str], cwd: Path) -> None:
    subprocess.run(cmd, cwd=str(cwd), check=True, capture_output=True)


def _setup_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _run(["git", "init", "-q", "-b", "main"], repo)
    _run(["git", "config", "user.email", "t@t"], repo)
    _run(["git", "config", "user.name", "t"], repo)
    (repo / "base.py").write_text("def f(): return 1\n")
    _run(["git", "add", "."], repo)
    _run(["git", "commit", "-q", "-m", "base"], repo)
    _run(["git", "checkout", "-q", "-b", "feature"], repo)
    (repo / "pr_change.py").write_text("def g(): return 2\n")
    _run(["git", "add", "."], repo)
    _run(["git", "commit", "-q", "-m", "pr"], repo)
    return repo


def test_diff_mode_dry_run_produces_evidence_no_evaluation(tmp_path: Path) -> None:
    """Dry-run diff mode writes evidence JSONL and no scored evaluation JSON."""
    repo = _setup_repo(tmp_path)
    output = tmp_path / "out"
    result = subprocess.run(
        quodeq_command(
            "evaluate", ".",
            "--diff-from", "main",
            "--dry-run",
            "--output", str(output),
        ),
        cwd=str(repo), env=checkout_env(tmp_path / "home"), capture_output=True, text=True, timeout=budget(45),
    )
    assert result.returncode == 0, f"stderr:\n{result.stderr}\nstdout:\n{result.stdout}"

    # A dry run never writes among the evaluations, whatever --output says:
    # its run lives under <QUODEQ_DIR>/dry-runs (the suite isolates QUODEQ_DIR).
    assert not output.exists() or not any(output.rglob("status.json"))
    dry_runs = Path(os.environ["QUODEQ_DIR"]) / "dry-runs"
    evidence_dirs = list(dry_runs.rglob("evidence"))
    assert evidence_dirs, (
        f"no evidence/ dir produced; out tree:\n"
        + "\n".join(str(p) for p in dry_runs.rglob("*"))
    )
    run_dir = evidence_dirs[0].parent

    # Diff mode writes per-dimension JSONL (empty in dry-run — the files exist
    # but have no rows because no AI ran). The directory-presence check is the
    # essential invariant: downstream `ci report --from-evidence` reads this.
    jsonl_files = list((run_dir / "evidence").glob("*_evidence.jsonl"))
    assert jsonl_files, "no evidence JSONL files produced"

    # Most importantly: no scored reports. The evaluation/ subdir may exist
    # (created by setup_run_dirs) but must contain no <dim>.json reports.
    eval_dir = run_dir / "evaluation"
    if eval_dir.exists():
        eval_jsons = list(eval_dir.glob("*.json"))
        assert not eval_jsons, f"unexpected scored reports in diff mode: {eval_jsons}"


def test_diff_mode_clean_scan_mutex_is_enforced(tmp_path: Path) -> None:
    """--diff-from + --clean-scan must return 1 at the process boundary.

    Note: --incremental is now a deprecated no-op alias (incremental scans are
    the default). The mutex is between --clean-scan and --diff-from.
    """
    repo = _setup_repo(tmp_path)
    result = subprocess.run(
        quodeq_command(
            "evaluate", ".",
            "--diff-from", "main", "--clean-scan",
            "--output", str(tmp_path / "out"),
        ),
        cwd=str(repo), env=checkout_env(tmp_path / "home"), capture_output=True, text=True, timeout=budget(45),
    )
    assert result.returncode == 1
    combined = result.stdout + result.stderr
    assert "--clean-scan" in combined and "--diff-from" in combined
