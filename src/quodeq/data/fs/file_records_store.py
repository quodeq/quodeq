"""Per-file records of a run, under ``{run_dir}/file_records/``.

Two JSONL files per dimension, the format of the run's other line logs
(``events.jsonl``, the evidence files):

- ``<dim>.calls.jsonl``: one line per model call, appended as the call
  returns (files in the batch, finish reason, time, tokens). One short line
  per call, which itself takes seconds, so it costs nothing next to it.
- ``<dim>.jsonl``: one line per file, written once when the dimension ends
  and replaced if the dimension runs again (``core/run/file_outcomes``).
- ``<dim>.cut/<n>.json``: the text of the n-th answer of the dimension that
  the output cap cut, referenced from its call line. Bounded per run
  (``CUT_ANSWERS_MAX_BYTES``): past it nothing more is kept.

Every write is best effort: the records are evidence about the run, so a
failed write is logged and never stops the analysis.
"""
from __future__ import annotations

import json
import logging
import threading
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from quodeq.data.fs.run_artifacts import write_replacing
from quodeq.data.fs.stream_files import decode_jsonl_objects
from quodeq.shared.validation import validate_path_segment

FILE_RECORDS_DIRNAME = "file_records"
_CALLS_SUFFIX = ".calls.jsonl"
_RECORDS_SUFFIX = ".jsonl"
_CUT_SUFFIX = ".cut"
# All cut answers of one run together; one cut at 32k tokens is ~150 KB.
CUT_ANSWERS_MAX_BYTES = 64 * 1024 * 1024
SKIPPED_RUN_CAP = "run_cap"
SKIPPED_WRITE_FAILED = "write_failed"

_logger = logging.getLogger(__name__)
_append_lock = threading.Lock()
_cut_lock = threading.Lock()


def _path(run_dir: Path, dimension: str, suffix: str) -> Path:
    validate_path_segment(dimension)
    return run_dir / FILE_RECORDS_DIRNAME / f"{dimension}{suffix}"


def _read_lines(path: Path) -> list[dict[str, Any]]:
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            return list(decode_jsonl_objects(fh))
    except OSError:
        return []


def append_call(run_dir: Path, dimension: str, entry: Mapping[str, Any]) -> None:
    """Append one model call to the dimension's call log."""
    try:
        path = _path(run_dir, dimension, _CALLS_SUFFIX)
        line = json.dumps(entry, separators=(",", ":")) + "\n"
        path.parent.mkdir(parents=True, exist_ok=True)
        with _append_lock, path.open("a", encoding="utf-8") as fh:
            fh.write(line)
    except (OSError, TypeError, ValueError) as exc:
        _logger.warning("Could not record a model call for %s in %s: %s", dimension, run_dir, exc)


def read_calls(run_dir: Path, dimension: str) -> list[dict[str, Any]]:
    """The dimension's call log, in the order the calls returned."""
    return _read_lines(_path(run_dir, dimension, _CALLS_SUFFIX))


def write_file_outcomes(run_dir: Path, dimension: str, records: Iterable[Mapping[str, Any]]) -> None:
    """Write the dimension's per-file records, replacing earlier ones."""
    try:
        path = _path(run_dir, dimension, _RECORDS_SUFFIX)
        text = "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in records)
        path.parent.mkdir(parents=True, exist_ok=True)
        write_replacing(path, lambda tmp: tmp.write_text(text, encoding="utf-8"))
    except (OSError, TypeError, ValueError) as exc:
        _logger.warning("Could not record the per-file outcomes of %s in %s: %s", dimension, run_dir, exc)


def _cut_bytes(records_dir: Path) -> int:
    return sum(p.stat().st_size for p in records_dir.glob(f"*{_CUT_SUFFIX}/*.json") if p.is_file())


def write_cut_answer(run_dir: Path, dimension: str, payload: Mapping[str, Any]) -> tuple[str | None, str | None]:
    """Keep one cut answer; ``(path relative to the run dir, None)`` or ``(None, why not)``.

    Numbered in the order they arrive. Nothing is written once the run's
    cut answers would pass ``CUT_ANSWERS_MAX_BYTES`` (``run_cap``).
    """
    try:
        cut_dir = _path(run_dir, dimension, _CUT_SUFFIX)
        text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        with _cut_lock:
            if _cut_bytes(cut_dir.parent) + len(text.encode("utf-8")) > CUT_ANSWERS_MAX_BYTES:
                return None, SKIPPED_RUN_CAP
            cut_dir.mkdir(parents=True, exist_ok=True)
            number = sum(1 for _ in cut_dir.glob("*.json")) + 1
            path = cut_dir / f"{number}.json"
            write_replacing(path, lambda tmp: tmp.write_text(text, encoding="utf-8"))
        return path.relative_to(run_dir).as_posix(), None
    except (OSError, TypeError, ValueError) as exc:
        _logger.warning("Could not keep a cut answer of %s in %s: %s", dimension, run_dir, exc)
        return None, SKIPPED_WRITE_FAILED
