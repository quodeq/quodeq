"""Run metadata types and directory-scanning helpers."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path

from quodeq.core.run.coverage import Coverage
from quodeq.core.run.settings_summary import RunSettingsSummary
from quodeq.core.run.state import RunState
from quodeq.data.fs.report_parser._date_utils import find_date_in_dir, normalize_date
from quodeq.shared.validation import validate_path_segment

_logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RunInfo:
    """Metadata for a single evaluation run (ID and date information)."""

    run_id: str
    date_iso: str | None
    date_label: str
    branch: str | None = None
    scope_path: str | None = None
    status: RunState = RunState.DONE  # RunState; DONE also covers legacy runs without status.json
    # Set only for an incomplete run (state done plus an incomplete_reason in
    # status.json): the files it read out of those it set out to read, and
    # why it left the rest (IncompleteReason value).
    coverage: Coverage | None = None
    incomplete_reason: str | None = None
    # What the run was made with (provider, models, effort, temperature),
    # from its settings.json; None for a run that recorded none.
    settings: RunSettingsSummary | None = None


def safe_read_dir(path: Path) -> list[os.DirEntry[str]]:
    """List directory entries, returning an empty list on OS errors.

    Materializes entries via scandir into a list.  This is intentional:
    callers iterate entries multiple times (e.g. markdown-backed pass then
    JSON-only pass in ``_evaluations.py``) and the entry count per directory
    is small, so full materialization is the correct trade-off here.

    Example::

        entries = safe_read_dir(Path("/data/reports"))
    """
    try:
        return list(os.scandir(path))
    except OSError as exc:
        _logger.debug(
            "Could not list directory %s: %s. Check path exists and file permissions are correct",
            path.name,
            exc,
        )
        return []


def parse_run_date(reports_root: Path, project: str, run_id: str) -> tuple[str | None, str]:
    """Read the date from evidence or evaluation files in a run directory."""
    validate_path_segment(project, run_id)
    run_dir = reports_root / project / run_id

    result = find_date_in_dir(run_dir / "evidence", "_evidence.json", safe_read_dir)
    if result:
        return result

    result = find_date_in_dir(run_dir / "evaluation", ".json", safe_read_dir)
    if result:
        return result

    fallback = normalize_date(run_id)
    if fallback:
        return fallback
    return None, run_id


def read_run_status(run_dir: Path) -> dict | None:
    """Read status.json if present. Returns its dict or None."""
    status_path = run_dir / "status.json"
    if not status_path.is_file():
        return None
    try:
        with status_path.open("r", encoding="utf-8") as fp:
            data = json.load(fp)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def incomplete_detail(state: RunState, raw: dict | None) -> dict:
    """``coverage``/``incomplete_reason`` RunInfo fields for an incomplete run, else none.

    Incomplete is derived on read: a ``done`` run whose status.json names
    an ``incomplete_reason``. The state on disk never changes, so a build
    that knows nothing of the reason reads the same run as plainly done.
    """
    reason = raw.get("incomplete_reason") if raw is not None else None
    if state is not RunState.DONE or not isinstance(reason, str) or not reason:
        return {}
    return {"coverage": Coverage.from_dict(raw.get("coverage")), "incomplete_reason": reason}
