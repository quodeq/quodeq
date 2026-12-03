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

A run without ``run.log`` is never taken for a dry run.
"""
from __future__ import annotations

from pathlib import Path

from quodeq.shared.constants import DRY_RUN_LOG_MARK, EVIDENCE_DIRNAME

_EVIDENCE_SUFFIX = "_evidence.jsonl"
_RUN_LOG = "run.log"
# The mark is logged right after the run's start lines; this is far past it.
_LOG_HEAD_BYTES = 64 * 1024
_MEMO_MAX = 4096

_memo: dict[tuple[str, int], bool] = {}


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
    key = (str(run_dir), stamp)
    cached = _memo.get(key)
    if cached is not None:
        return cached
    verdict = _evidence_all_empty(run_dir) and _log_has_mark(log_path)
    if len(_memo) >= _MEMO_MAX:
        _memo.clear()
    _memo[key] = verdict
    return verdict
