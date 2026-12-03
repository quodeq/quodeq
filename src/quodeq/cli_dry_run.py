"""Where ``quodeq evaluate --dry-run`` writes, and what it tells the caller.

A dry run makes no model call and evaluates nothing, so it must never show
up as an evaluation (History, latest, trend, Compare, caches, storage,
publishing). It still walks the whole pipeline, which is what CI smoke
tests and experiment scripts use it for, and it still records the resolved
settings (provider, model, effort, temperature and where each came from).

Its run folder therefore goes under ``<quodeq dir>/dry-runs`` (by default
``~/.quodeq/dry-runs/<project>/<run>/``), outside every evaluations folder
and whatever ``--output`` says (a warning says so when ``-o`` names another
folder). Only the newest ``KEEP_DRY_RUNS`` dry runs of a project are kept.

What a script gets: the log names ``settings.json``, and the LAST line of
stdout is one JSON object, ``{"dry_run": true, "settings_path": ...,
"settings": {...}}``. Lines before it (progress markers, the score line)
are what any run prints.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from quodeq.core.run.settings import SETTINGS_FILENAME
from quodeq.core.utils.io import is_within
from quodeq.data.fs.dry_run_runs import prune_dry_runs
from quodeq.data.fs.run_settings_store import read_run_settings
from quodeq.shared.constants import DRY_RUNS_DIRNAME
from quodeq.shared.env_paths import get_evaluations_dir, get_quodeq_dir
from quodeq.shared.logging import log_info, log_warning

# Dry runs kept per project under dry-runs/; older ones are deleted after each dry run.
KEEP_DRY_RUNS = 10


def is_dry_run(args: argparse.Namespace) -> bool:
    """True for ``quodeq evaluate --dry-run``."""
    return bool(getattr(args, "dry_run", False))


def dry_runs_root() -> Path:
    """The folder dry runs write to: never an evaluations folder."""
    return get_quodeq_dir() / DRY_RUNS_DIRNAME


def route_dry_run_output(args: argparse.Namespace) -> None:
    """Point a dry run's ``--output`` at :func:`dry_runs_root`; a real run is left alone."""
    if not is_dry_run(args):
        return
    root = dry_runs_root()
    asked = getattr(args, "output", None)
    # argparse fills the evaluations folder in when -o is not given.
    if asked and Path(asked).expanduser().resolve() != Path(get_evaluations_dir()).expanduser().resolve():
        log_warning(f"--output is ignored by a dry run: it writes to {root}, never among the evaluations.")
    args.output = str(root)


def report_dry_run(run_dir: Path) -> None:
    """Tell the caller nothing was evaluated, print the resolved settings as
    stdout's last line, and drop the project's oldest dry runs."""
    settings_path = run_dir / SETTINGS_FILENAME
    log_info("Dry run: no model was called and nothing was added to your evaluations.")
    log_info(f"Resolved settings: {settings_path}")
    record = read_run_settings(run_dir)
    print(json.dumps({"dry_run": True, "settings_path": str(settings_path), "settings": record}), flush=True)
    project_dir = run_dir.parent
    if is_within(project_dir, dry_runs_root()):
        prune_dry_runs(project_dir, KEEP_DRY_RUNS)
