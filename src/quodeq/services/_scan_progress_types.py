"""Data shapes for live scan progress.

Split from ``scan_progress.py`` (into its own module rather than folded into
``_scan_progress_dims.py``) so both that module and the ``scan_progress.py``
facade can import them without a cycle. ``ProgressContext`` lives here for
the same reason: both ``scan_progress.py`` and ``_scan_progress_dims.py``
build or consume it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from quodeq.core.run.coverage import Coverage
from quodeq.core.run.dimensions import DimState
from quodeq.services._live_tally_memo import LiveTallyMemo


@dataclass(frozen=True)
class ProgressContext:
    """Run-level scalars gathered once per tick, threaded through the
    progress builders instead of re-passed as individual positional args."""
    run_dir: Path
    status: dict
    state: str
    is_terminal: bool
    total_elapsed_s: float | None
    run_budget_s: int | None
    project_files: int
    dim_estimates: dict[str, Any]
    dim_records: dict
    dim_ids: list[str]
    evidence_dir: Path
    evaluators_dir: Path | None
    compiled_dir: Path | None
    # None resolves to the one process-wide DEFAULT_LIVE_TALLY_MEMO at the
    # point of use (services/_process_owners.py); tests inject a fresh
    # LiveTallyMemo() instead for isolation.
    live_tallies: LiveTallyMemo | None = None
    # False skips the per-dimension evidence tally (counts read as zero): a
    # caller that needs only files and time never opens the evidence, so an
    # archived run is read without being restored.
    tally_findings: bool = True


@dataclass(frozen=True)
class CoverageProgress:
    """A stored coverage record (core/run/coverage.py) as the progress API sends it."""

    files_total: int
    files_read: int
    files_failed: int
    files_not_reached: int
    files_excluded: int

    @classmethod
    def from_record(cls, raw: object) -> "CoverageProgress | None":
        """Validate a dimensions.json / status.json record; None when absent or malformed."""
        coverage = Coverage.from_dict(raw)
        return cls(**coverage.to_dict()) if coverage is not None else None


@dataclass
class DimProgress:
    id: str
    state: DimState
    files: dict
    violations: int = 0
    compliance: int = 0
    duplicates: int = 0
    suppressed: int = 0  # re-found findings already dismissed/deleted in the dashboard
    quarantined: int = 0  # findings whose principle is not in the dimension's standard
    elapsed_s: float | None = None
    active_agents: int = 0
    estimate_reason: str | None = None  # see _dim_estimates module docstring
    exit_reason: str | None = None
    files_cached: int | None = None        # files already analyzed in previous runs
    files_project_total: int | None = None  # all dispatchable source files for this dim
    files_excluded: int | None = None       # files the provider can never dispatch (size cap)
    # Files read, failed and never reached, recorded when the dimension finished.
    coverage: CoverageProgress | None = None


@dataclass
class ScanProgress:
    job_id: str
    state: str
    phase: str | None
    current_dimension: str | None
    project_files: int
    total_elapsed_s: float | None
    # The time limit is one deadline for the whole run, shared across all
    # selected dimensions — never a per-dimension allowance.
    budget_s: int | None = None
    # Run-level exit_reason from status.json (e.g. "provider_fatal",
    # "failure_streak"). Lets the UI say WHY a failed run stopped instead of
    # only that it did.
    exit_reason: str | None = None
    dimensions: list[DimProgress] = field(default_factory=list)
    # The run's file counts summed over its dimensions, from status.json once
    # the run has ended (see core/run/coverage.py).
    coverage: CoverageProgress | None = None
    # Why a done run left files unread (core/run/completeness.py);
    # None when it read every file, and for every other state.
    incomplete_reason: str | None = None
