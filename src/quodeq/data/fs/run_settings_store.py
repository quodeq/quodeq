"""Reads/writes ``{run_dir}/settings.json``: the settings a run actually ran with.

The record's shape lives in ``core/run/settings``. Writes are atomic
(tmp + rename) and serialised in-process, since the dimensions of a pool
run add their call settings from worker threads.
"""
from __future__ import annotations

import json
import logging
import threading
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from quodeq.core.run.settings import SETTINGS_FILENAME, SETTINGS_SCHEMA_VERSION, new_record, with_api_settings
from quodeq.data.fs.run_artifacts import replace_json_file

_logger = logging.getLogger(__name__)
_write_lock = threading.Lock()


def read_run_settings(run_dir: Path) -> dict[str, Any] | None:
    """The run's settings record, or None when missing or unreadable."""
    try:
        data = json.loads((run_dir / SETTINGS_FILENAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def run_settings_stamp(run_dir: Path) -> tuple[int, int] | None:
    """The run's ``settings.json`` mtime and size, or None without one.

    Kept apart from ``run_files.run_fingerprint``, which keys the persisted score
    rows: the record names what the run was made with and never feeds a
    score, so it must not invalidate them.
    """
    try:
        stat = (run_dir / SETTINGS_FILENAME).stat()
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size


def write_run_settings(run_dir: Path, run: Mapping[str, Any], sources: Mapping[str, str]) -> None:
    """Write the record a run starts with, replacing any earlier one."""
    with _write_lock:
        replace_json_file(run_dir / SETTINGS_FILENAME, new_record(run, sources), indent=2)


def record_api_settings(run_dir: Path, dimension: str | None, api: Mapping[str, Any]) -> None:
    """Add one dimension's call settings to the record.

    Best effort: the record is evidence about the run, so a failed write is
    logged and never stops the analysis.
    """
    with _write_lock:
        updated = with_api_settings(read_run_settings(run_dir), dimension, api)
        if updated is None:
            return
        try:
            replace_json_file(run_dir / SETTINGS_FILENAME, updated, indent=2)
        except (OSError, TypeError, ValueError) as exc:
            _logger.warning("Could not record the call settings in %s: %s", run_dir, exc)


def record_run_section(run_dir: Path, key: str, value: Mapping[str, Any]) -> None:
    """Set one top-level section of the record (``model_identity``, ``standards``).

    Best effort like ``record_api_settings``: a failed write is logged.
    """
    with _write_lock:
        updated = read_run_settings(run_dir) or {"schema_version": SETTINGS_SCHEMA_VERSION}
        updated[key] = dict(value)
        try:
            replace_json_file(run_dir / SETTINGS_FILENAME, updated, indent=2)
        except (OSError, TypeError, ValueError) as exc:
            _logger.warning("Could not record %s in %s: %s", key, run_dir, exc)
