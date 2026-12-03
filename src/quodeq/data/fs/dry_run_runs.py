"""Recognise a dry run that an older release left in an evaluations folder.

Until dry runs moved to their own folder (``DRY_RUNS_DIRNAME`` under the
quodeq state dir), ``quodeq evaluate --dry-run`` wrote a full run folder
into the evaluations folder with ``status.json`` reading ``done``. It
evaluated nothing, so every run reader skips it; nothing is deleted.

The rule, cheapest test first:

1. every ``evidence/*_evidence.jsonl`` is empty (a dry run never writes a
   finding row), and there is at least one;
2. the head of ``run.log`` holds ``DRY_RUN_LOG_MARK``, the line every dry
   run has logged per dimension since the flag exists and that no other
   run ever logs.

A run without ``run.log`` is never taken for a dry run. The same rule
recognises the dry runs under ``DRY_RUNS_DIRNAME``, which is what
:func:`prune_dry_runs` relies on to delete nothing else.
"""
from __future__ import annotations

import shutil
from collections import OrderedDict
from pathlib import Path

from quodeq.shared.constants import DRY_RUN_LOG_MARK, EVIDENCE_DIRNAME

_EVIDENCE_SUFFIX = "_evidence.jsonl"
_RUN_LOG = "run.log"
# The mark is logged right after the run's start lines; this is far past it.
_LOG_HEAD_BYTES = 64 * 1024
_MEMO_MAX = 4096

# run dir -> (run.log mtime, verdict). One entry per run, so a live run
# rewriting its log updates its entry instead of adding one; least recently
# used runs go first once the memo is full.
_memo: OrderedDict[str, tuple[int, bool]] = OrderedDict()


def _evidence_all_empty(run_dir: Path) -> bool:
    try:
        files = [p for p in (run_dir / EVIDENCE_DIRNAME).iterdir() if p.name.endswith(_EVIDENCE_SUFFIX)]
        return bool(files) and all(p.stat().st_size == 0 for p in files)
    except OSError:
        return False


def _log_has_mark(log_path: Path) -> bool:
    try:
        with log_path.open("rb") as fh:
            head = fh.read(_LOG_HEAD_BYTES)
    except OSError:
        return False
    return DRY_RUN_LOG_MARK.encode("utf-8") in head


def is_legacy_dry_run(run_dir: Path) -> bool:
    """True when *run_dir* is a dry run an older release wrote among real runs.

    Remembered per ``run.log`` mtime, so the run readers that call this for
    every run on every listing read each log at most once.
    """
    log_path = run_dir / _RUN_LOG
    try:
        stamp = log_path.stat().st_mtime_ns
    except OSError:
        return False
    key = str(run_dir)
    cached = _memo.get(key)
    if cached is not None and cached[0] == stamp:
        _memo.move_to_end(key)
        return cached[1]
    verdict = _evidence_all_empty(run_dir) and _log_has_mark(log_path)
    _memo[key] = (stamp, verdict)
    _memo.move_to_end(key)
    while len(_memo) > _MEMO_MAX:
        _memo.popitem(last=False)
    return verdict


def _started(run_dir: Path) -> int:
    try:
        return (run_dir / "status.json").stat().st_mtime_ns
    except OSError:
        return 0


def prune_dry_runs(project_dir: Path, keep: int) -> list[Path]:
    """Delete all but the *keep* newest dry runs of *project_dir*; return what went.

    Only for a project folder under ``DRY_RUNS_DIRNAME``. A folder the rule
    above does not recognise as a dry run is never touched.
    """
    runs = [d for d in project_dir.iterdir() if d.is_dir() and is_legacy_dry_run(d)]
    runs.sort(key=lambda d: (_started(d), d.name), reverse=True)
    removed: list[Path] = []
    for run_dir in runs[keep:]:
        shutil.rmtree(run_dir, ignore_errors=True)
        _memo.pop(str(run_dir), None)
        if not run_dir.exists():
            removed.append(run_dir)
    return removed
