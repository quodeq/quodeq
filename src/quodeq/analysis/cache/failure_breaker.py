"""Which failure-streak breaker a dimension runs with, and what its trip means.

A normal run stops a dimension after ``failure_streak_threshold`` files fail
in a row (``QUODEQ_FAILURE_STREAK``, default 5; 0 disables). When that stop
is off (``stop_after_failures``, turned off by ``--research``) the breaker
watches for one thing only: a model server that does not answer. It counts
the files whose call got no answer (cause ``no_answer``: not reached, timed
out, or a 5xx; never a cut answer or a 4xx), and trips while no file of the
run has been analysed. Without it every remaining file would wait out its
read timeout.

That trip is provisional. It cancels the dispatch at once, but calls already
in flight in the pool may still come back ``ok``. Once the pool has drained,
``settle_trip`` decides: if any file of the run has now been analysed the
trip is void, its cancel is released and the files never sent go out again;
otherwise the stop stands and is recorded in ``settings.json``
(``NO_SUCCESS_STOP_SECTION``). Nothing is recorded for a void trip.
"""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from quodeq.analysis.cache.failure_streak import FailureStreakWatcher, TripEvent
from quodeq.analysis.errors import REASON_CIRCUIT_BREAKER
from quodeq.analysis.run_types import RunConfig
from quodeq.data.fs.evidence_markers import latest_file_status, tally_evidence_markers
from quodeq.data.fs.run_settings_store import record_run_section
from quodeq.shared import cancellation

NO_SUCCESS_STOP_SECTION = "stopped_before_any_success"
NO_SUCCESS_STOP_REASON = "model_server_did_not_answer"
_EVIDENCE_GLOB = "*_evidence.jsonl"


def _other_dimensions_succeeded(jsonl: Path) -> bool:
    """True when an earlier dimension of the run analysed a file (an ``ok`` marker)."""
    for other in jsonl.parent.glob(_EVIDENCE_GLOB):
        if other != jsonl and tally_evidence_markers(other)[0] > 0:
            return True
    return False


def build_failure_breaker(config: RunConfig, jsonl: Path) -> FailureStreakWatcher:
    """The breaker for the dimension whose evidence file is *jsonl*; not started.

    The CLI already folded QUODEQ_FAILURE_STREAK into the options; 0
    disables either kind, negative values clamp to 0.
    """
    opts = config.options
    threshold = max(0, opts.failure_streak_threshold)
    if opts.stop_after_failures:
        return FailureStreakWatcher(jsonl, threshold=threshold)
    return FailureStreakWatcher(
        jsonl, threshold=threshold, before_success_only=True,
        prior_success=lambda: _other_dimensions_succeeded(jsonl),
    )


def settle_trip(
    config: RunConfig, dim_id: str, breaker: FailureStreakWatcher, files: Iterable[str],
) -> set[str] | None:
    """Settle a dead-server trip once the pool has drained.

    Returns the files of *files* still to send when the trip turned out void
    (a file of the run was analysed after all), with the breaker's cancel
    released. Returns None when the trip stands, or for a normal breaker,
    whose trip is handled as before. A standing dead-server stop is recorded.
    """
    jsonl = breaker.jsonl_path
    event = breaker.trip_event
    if event is None or not breaker.before_success_only:
        return None
    if tally_evidence_markers(jsonl)[0] == 0 and not _other_dimensions_succeeded(jsonl):
        _record_stop(config.run_dir, dim_id, event)
        return None
    if cancellation.cancel_reason() != REASON_CIRCUIT_BREAKER:
        return None  # a signal or a fatal provider error holds the run: keep it
    cancellation.reset()
    marked = latest_file_status(jsonl)
    return {f for f in files if f not in marked}


def _record_stop(run_dir: Path | None, dim_id: str, event: TripEvent) -> None:
    """Say in ``settings.json`` that the run stopped on a server that did not answer.

    The breaker and the dimension runner already log the trip and the stop.
    """
    if run_dir is None:
        return
    record_run_section(run_dir, NO_SUCCESS_STOP_SECTION, {
        "reason": NO_SUCCESS_STOP_REASON,
        "dimension": dim_id,
        "streak": event.streak,
        "files": [e.file for e in event.recent],
    })
