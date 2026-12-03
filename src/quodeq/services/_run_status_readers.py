"""status.json readers for index-served run snapshots.

Split out of ``_evaluations_index.py``: external (``ext-``) runs
are not tracked by JobManager, so their dashboard-facing fields (dimensions,
deadline, provider/model, time limit) are read straight from disk. All five
readers, plus ``build_job_snapshot`` which assembles a ``JobSnapshot`` from
an index ``RunRow`` using them, live here; ``_evaluations_index.py``
re-exports every name for backward compatibility. ``status_json_terminal``
(the terminal-state check) also lives here — ``_run_index_fs.py``
needs it too, and putting it in ``_evaluations_index.py`` would have made
that a circular import.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from quodeq.core.run.job_status import JobStatus, is_external_job_id
from quodeq.core.run.origin import RunOrigin
from quodeq.core.run.queue_wait import QUEUE_WAIT_KEY, QueueWait, queue_wait_from_dict
from quodeq.core.run.state import TERMINAL_STATES
from quodeq.core.types.job import JobSnapshot
from quodeq.services.wiring import read_repository_info, read_run_state, read_run_status_json, tail_run_log  # noqa: F401
from quodeq.services.wiring import run_index as _run_index


def status_json_terminal(run_dir: Path) -> bool:
    """Return True when the run's status.json says it ended."""
    state = read_run_state(run_dir)
    return state is not None and state in TERMINAL_STATES


def _load_status_json(run_dir: Path) -> dict:
    """Load and parse status.json; ``{}`` when missing, unreadable, or not a dict."""
    data = read_run_status_json(run_dir)
    return data if isinstance(data, dict) else {}


def _dimensions_from_data(run_dir: Path, data: dict | None) -> list[str] | None:
    """Extract dimensions from parsed status.json data."""
    if data is None:
        return None
    dims = data.get("dimensions")
    if not isinstance(dims, list):
        return None
    if dims:
        return dims
    from quodeq.shared.dim_estimates_io import read_dim_estimates
    from quodeq.services.wiring import read_dimensions
    recovered: dict[str, None] = {}
    dim_records = read_dimensions(run_dir).get("dimensions")
    record_keys = dim_records.keys() if isinstance(dim_records, dict) else ()
    for key in (*record_keys, *read_dim_estimates(run_dir).keys()):
        recovered.setdefault(key, None)
    return list(recovered) if recovered else dims


def _time_limit_from_data(data: dict | None) -> int | None:
    """Extract time_limit_s from parsed status.json data."""
    if data is None:
        return None
    raw = data.get("time_limit_s")
    return raw if isinstance(raw, int) else None


def _deadline_from_data(data: dict | None) -> str | None:
    """Extract deadline_at from parsed status.json data."""
    if data is None:
        return None
    val = data.get("deadline_at")
    return val if isinstance(val, str) else None


def _provider_model_from_data(data: dict | None) -> tuple[str | None, str | None]:
    """Extract (ai_provider, ai_model) from parsed status.json data."""
    if data is None:
        return (None, None)
    provider = data.get("ai_provider")
    model = data.get("ai_model")
    return (
        provider if isinstance(provider, str) else None,
        model if isinstance(model, str) else None,
    )


def _commit_from_data(data: dict | None) -> str | None:
    """Extract commit_sha from parsed status.json data."""
    val = (data or {}).get("commit_sha")
    return val if isinstance(val, str) and val else None


# Where a project folder names its git origin: a project added in the app records the URL it was
# registered with; a CLI or CI evaluation (a PR review's throwaway project) records only the
# normalised remote it ran in.
_ORIGIN_KEYS = ("originUrl", "remote_url")


def read_origin_url(run_dir: Path) -> str | None:
    """The git origin of the project folder that holds *run_dir*, or None."""
    info = read_repository_info(run_dir.parent)
    if not isinstance(info, dict):
        return None
    for key in _ORIGIN_KEYS:
        url = info.get(key)
        if isinstance(url, str) and url:
            return url
    return None


def read_dimensions_from_status(run_dir: Path) -> list[str] | None:
    """Read the `dimensions` list from status.json, or None if unavailable.

    "All dimensions" runs record an empty list (the raw, unresolved CLI
    filter is None). The UI fetches per-dim evals from this list, so an
    empty one blanks the live findings feed for every full scan served via
    the index. Recover the resolved list from the per-dim sidecars, the
    same fallback scan_progress uses.
    """
    return _dimensions_from_data(run_dir, _load_status_json(run_dir))


def read_time_limit_from_status(run_dir: Path) -> int | None:
    """Read the run budget (`time_limit_s`) from status.json, or None."""
    return _time_limit_from_data(_load_status_json(run_dir))


def read_deadline_from_status(run_dir: Path) -> str | None:
    """Read the `deadline_at` ISO string from status.json, or None.

    External (CLI) runs are not tracked by JobManager so they don't go
    through the marker-parsing path that sets ``Job.deadline_at``. Reading
    directly from status.json keeps the dashboard's countdown ticking.
    """
    return _deadline_from_data(_load_status_json(run_dir))


def read_provider_model_from_status(run_dir: Path) -> tuple[str | None, str | None]:
    """Read (ai_provider, ai_model) from status.json, or (None, None).

    External (CLI) runs aren't tracked by JobManager, so they don't carry
    provider/model on an in-memory Job. Reading directly from status.json
    keeps the dashboard's in-progress card self-describing for ext- runs.
    """
    return _provider_model_from_data(_load_status_json(run_dir))


@dataclass(frozen=True, slots=True)
class StatusFields:
    """The status.json-backed fields of an index-served job (and its log tail)."""

    logs: list[str] = field(default_factory=list)
    dimensions: list[str] | None = None
    deadline_at: str | None = None
    ai_provider: str | None = None
    ai_model: str | None = None
    time_limit_s: int | None = None
    commit_sha: str | None = None
    origin: RunOrigin | None = None
    queue_wait: QueueWait | None = None


def _read_enriched_status_fields(run_dir: Path, *, with_logs: bool = True) -> StatusFields:
    """Best-effort read of the status.json-backed fields, parsing the file once.

    With ``with_logs=False`` the 500-line run-log tail is skipped and logs is [].
    """
    logs: list[str] = []
    if with_logs:
        try:
            logs = tail_run_log(run_dir)
        except (OSError, ValueError):
            logs = []
    try:
        data = _load_status_json(run_dir)
    except (OSError, ValueError):
        data = None
    ai_provider, ai_model = _provider_model_from_data(data)
    return StatusFields(
        logs=logs,
        dimensions=_dimensions_from_data(run_dir, data),
        deadline_at=_deadline_from_data(data),
        ai_provider=ai_provider,
        ai_model=ai_model,
        time_limit_s=_time_limit_from_data(data),
        commit_sha=_commit_from_data(data),
        origin=RunOrigin.from_dict((data or {}).get("origin")),
        queue_wait=queue_wait_from_dict((data or {}).get(QUEUE_WAIT_KEY)),
    )


def _origin_from_row(origin_json: str) -> RunOrigin | None:
    try:
        return RunOrigin.from_dict(json.loads(origin_json))
    except ValueError:
        return None


def _dimensions_from_row(dimensions_json: str | None) -> list[str] | None:
    try:
        dims = json.loads(dimensions_json) if dimensions_json else None
    except ValueError:
        return None
    return dims if isinstance(dims, list) else None


def build_job_snapshot(row: "_run_index.RunRow", *, with_logs: bool = True) -> JobSnapshot:
    """Assemble a ``JobSnapshot`` from an index row, enriched from status.json.

    ``with_logs=False`` leaves ``logs`` empty instead of tailing run.log.
    List reads pass it for non-running rows only: the dashboard adopts a
    running CLI job straight from the list and shows its logs.
    """
    run_dir = Path(row.run_dir) if row.run_dir else None
    fields = _read_enriched_status_fields(run_dir, with_logs=with_logs) if run_dir else StatusFields()
    origin = _origin_from_row(row.origin_json) if row.origin_json else fields.origin
    return JobSnapshot(
        job_id=row.job_id,
        status=row.state,
        command="",
        started_at=row.started_at,
        ended_at=row.finalized_at,
        exit_code=None,
        logs=fields.logs,
        output_project=row.project_uuid,
        output_run_id=row.run_id,
        phase=row.phase,
        deadline_at=fields.deadline_at,
        current_dimension=row.current_dimension,
        dimensions=_dimensions_from_row(row.dimensions_json) or fields.dimensions,
        error=row.exit_reason,
        source="external" if is_external_job_id(row.job_id) else "internal",
        exit_reason=row.exit_reason,
        ai_provider=row.ai_provider or fields.ai_provider,
        ai_model=row.ai_model or fields.ai_model,
        time_limit_s=fields.time_limit_s,
        commit_sha=row.commit_sha or fields.commit_sha,
        origin_url=read_origin_url(run_dir) if run_dir else None,
        origin=origin,
        queue_wait=fields.queue_wait if row.state == JobStatus.RUNNING else None,  # never on an ended run
    )
