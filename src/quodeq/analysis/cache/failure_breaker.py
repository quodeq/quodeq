"""Which failure-streak breaker a dimension runs with, from the run's options.

A normal run stops a dimension after ``failure_streak_threshold`` files fail
in a row (``QUODEQ_FAILURE_STREAK``, default 5; 0 disables). When that stop
is off (``stop_after_failures``, turned off by ``--research``) the same
breaker still watches, but only stops a run in which nothing has succeeded:
no file analysed in this dimension or an earlier one. That is a dead model
server, and without it every remaining file would wait out its read
timeout. Once one file succeeds it never fires, so it cannot cut the hard
files of a healthy run.

When it fires it says so in the run's ``settings.json`` (section
``NO_SUCCESS_STOP_SECTION``).
"""
from __future__ import annotations

from pathlib import Path

from quodeq.analysis.cache.failure_streak import FailureStreakWatcher, TripEvent
from quodeq.analysis.run_types import RunConfig
from quodeq.data.fs.evidence_markers import tally_evidence_markers
from quodeq.data.fs.run_settings_store import record_run_section

NO_SUCCESS_STOP_SECTION = "stopped_before_any_success"
NO_SUCCESS_STOP_REASON = "no_file_analysed"
_EVIDENCE_GLOB = "*_evidence.jsonl"


def _other_dimensions_succeeded(jsonl: Path) -> bool:
    """True when an earlier dimension of the run analysed a file (an ``ok`` marker)."""
    for other in jsonl.parent.glob(_EVIDENCE_GLOB):
        if other != jsonl and tally_evidence_markers(other)[0] > 0:
            return True
    return False


def _record_stop(run_dir: Path | None, dim_id: str, event: TripEvent) -> None:
    """Say in ``settings.json`` that the run stopped before any file was analysed.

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


def build_failure_breaker(config: RunConfig, dim_id: str, jsonl: Path) -> FailureStreakWatcher:
    """The breaker for *dim_id*'s evidence file *jsonl*; not started.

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
        on_trip=lambda event: _record_stop(config.run_dir, dim_id, event),
    )
