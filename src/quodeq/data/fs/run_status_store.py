"""Reads/writes ``{run_dir}/status.json`` (state machine in core/run/state).

All state transitions go through ``validate_transition``; hand-rolled JSON is
never written to disk by any other code path.

Failure philosophy: file reads return ``None`` on missing/corrupt; writes
raise only on illegal state transitions or genuine IO errors caller can
propagate.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path
from typing import Any

from quodeq.core.run.state import (  # noqa: F401 — re-exported API
    SCHEMA_VERSION,
    STATUS_FILENAME,
    TERMINAL_STATES,
    IllegalTransitionError,
    RunState,
    RunStatus,
    UnsupportedSchemaError,
    validate_transition,
)
from quodeq.core.run.queue_wait import QUEUE_WAIT_KEY, queue_wait_to_dict
from quodeq.data.fs.run_artifacts import replace_json_file
from quodeq.shared.clock import ISO_SECONDS, utc_now_iso

_logger = logging.getLogger(__name__)

# Reentrant: the lifecycle SIGINT/SIGTERM handler runs on the main thread and
# writes status itself. A plain Lock deadlocks when the signal interrupts a
# frame that is already inside write_status holding the lock. Cross-thread
# exclusion is unchanged; the atomic tmp+rename keeps reentrant interleaving
# consistent (the handler raises SystemExit, so the interrupted write's
# remaining statements never run).
_write_lock = threading.RLock()


def _build_status_payload(status: RunStatus) -> dict[str, Any]:
    pid = status.pid
    if pid is None:
        pid = os.getpid()
    finalized_at = status.finalized_at
    if finalized_at is None and status.state in TERMINAL_STATES:
        finalized_at = utc_now_iso(timespec=ISO_SECONDS)
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "job_id": status.job_id,
        "state": status.state.value,
        "started_at": status.started_at,
        "updated_at": utc_now_iso(timespec=ISO_SECONDS),
        "finalized_at": finalized_at,
        "phase": status.phase,
        "current_dimension": status.current_dimension,
        "dimensions": status.dimensions,
        "pid": pid,
        "exit_reason": status.exit_reason,
        "deadline_at": status.deadline_at,
    }
    if status.time_limit_s is not None:
        payload["time_limit_s"] = status.time_limit_s
    if status.ai_provider is not None:
        payload["ai_provider"] = status.ai_provider
    if status.ai_model is not None:
        payload["ai_model"] = status.ai_model
    if status.commit_sha is not None:
        payload["commit_sha"] = status.commit_sha
    if status.commit_dirty is not None:
        payload["commit_dirty"] = status.commit_dirty
    if status.origin is not None:
        payload["origin"] = status.origin.to_dict()
    if status.grade_algo_version is not None:
        payload["grade_algo_version"] = status.grade_algo_version
    if status.coverage is not None:
        payload["coverage"] = status.coverage.to_dict()
    if status.incomplete_reason is not None:
        payload["incomplete_reason"] = status.incomplete_reason
    if status.queue_wait is not None and status.state not in TERMINAL_STATES:
        payload[QUEUE_WAIT_KEY] = queue_wait_to_dict(status.queue_wait)
    return payload


def write_status(run_dir: Path, status: RunStatus) -> None:
    """Atomically write status.json for *status*.

    Writes a unique temp file and renames it over status.json, so readers
    never see a partial file.
    Caller is responsible for calling ``validate_transition`` first if a
    transition is being performed.
    """
    payload = _build_status_payload(status)
    final_path = run_dir / STATUS_FILENAME
    with _write_lock:
        replace_json_file(final_path, payload, indent=2)


def read_status(run_dir: Path) -> dict[str, Any] | None:
    """Return parsed status.json or None if missing/corrupt.

    Raises UnsupportedSchemaError if the schema_version is newer than this code supports.
    """
    path = run_dir / STATUS_FILENAME
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, FileNotFoundError):
        return None
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        _logger.warning("corrupt status.json at %s", path)
        return None
    if not isinstance(data, dict):
        _logger.warning("status.json contains non-dict JSON at %s", path)
        return None
    schema = data.get("schema_version", 0)
    if isinstance(schema, int) and schema > SCHEMA_VERSION:
        raise UnsupportedSchemaError(f"status.json schema_version={schema} newer than supported ({SCHEMA_VERSION})")
    return data
