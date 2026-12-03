"""Where ``quodeq evaluate --dry-run`` writes, and what it tells the caller.

A dry run makes no model call and evaluates nothing, so it must never show
up as an evaluation (History, latest, trend, Compare, caches, storage,
publishing). It still walks the whole pipeline, which is what CI smoke
tests and experiment scripts use it for, and it still records the resolved
settings (provider, model, effort, temperature and where each came from).

Its run folder therefore goes under ``<quodeq dir>/dry-runs`` (by default
``~/.quodeq/dry-runs/<project>/<run>/``), outside every evaluations folder
and whatever ``--output`` says; the CLI prints the resolved settings and the
path of their ``settings.json`` at the end.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from quodeq.core.run.settings import SETTINGS_FILENAME
from quodeq.data.fs.run_settings_store import read_run_settings
from quodeq.shared.constants import DRY_RUNS_DIRNAME
from quodeq.shared.env_paths import get_quodeq_dir
from quodeq.shared.logging import log_info


def is_dry_run(args: argparse.Namespace) -> bool:
    """True for ``quodeq evaluate --dry-run``."""
    return bool(getattr(args, "dry_run", False))


def dry_runs_root() -> Path:
    """The folder dry runs write to: never an evaluations folder."""
    return get_quodeq_dir() / DRY_RUNS_DIRNAME


def route_dry_run_output(args: argparse.Namespace) -> None:
    """Point a dry run's ``--output`` at :func:`dry_runs_root`; a real run is left alone."""
    if is_dry_run(args):
        args.output = str(dry_runs_root())


def report_dry_run(run_dir: Path) -> None:
    """Tell the caller nothing was evaluated, and print the resolved settings."""
    log_info("Dry run: no model was called and nothing was added to your evaluations.")
    log_info(f"Resolved settings: {run_dir / SETTINGS_FILENAME}")
    record = read_run_settings(run_dir)
    if record is not None:
        print(json.dumps(record, indent=2), flush=True)
