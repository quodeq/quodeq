"""Protocol definitions for the action provider abstraction layer."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol, runtime_checkable

from quodeq.core.types.sync_phase import SyncPhase
from quodeq.services.wiring_sync import ProgressUpdate
from quodeq.core.types import EvalPending, JobSnapshot, ViolationResponse, ViolationSummary
from quodeq.shared.git_errors import GitFailureKind
from quodeq.shared.constants import (  # re-export for backward compat
    DEFAULT_MAX_SUBAGENTS,
    DEFAULT_TIME_LIMIT,
)


@dataclass
class EvaluationOptions:
    """Options controlling an evaluation run (discipline, dimensions, scoring mode)."""
    discipline: str | None = None
    dimensions: str = ""
    numerical: bool = False
    ai_cmd: str | None = None
    ai_cmd_path: str | None = None
    ai_model: str | None = None
    subagent_model: str | None = None
    ai_effort: str | None = None
    ai_temperature: float | None = None  # None: the default temperature
    verify_findings: bool = True
    max_subagents: int = DEFAULT_MAX_SUBAGENTS
    time_limit: int = DEFAULT_TIME_LIMIT
    # Exit non-zero when the run leaves any file unread (--require-complete).
    require_complete: bool = False
    clean_scan: bool = False
    branch: str | None = None
    scope_path: str | None = None
    context_size: int = 0
    # repr=False: logging or a traceback that prints the options must not print the key.
    provider_api_key: str = field(default="", repr=False)
    provider_api_base: str = ""


ProgressCallback = Callable[[ProgressUpdate], None]
PhaseCallback = Callable[[SyncPhase], None]


@dataclass(frozen=True)
class NewProjectSpec:
    """Request-boundary-validated inputs for registering a new project.

    The route builds this after its own request-boundary checks (repo-URL
    shape, cloneDest containment under home, local-path allowlist); the
    provider's ``create_project`` owns everything from here on (duplicate
    detection, clone + scan, rollback on failure). ``register_project`` takes
    the same spec; a local path needs only ``repo`` and ``discipline``.
    """
    repo: str
    discipline: str | None
    scope_path: str | None = None
    clone_dest: str | None = None
    ephemeral: bool = False
    # Environment for the clone subprocess, from the access ladder; None = ambient git.
    git_env: dict[str, str] | None = field(default=None, repr=False)
    # What to clone when it differs from ``repo`` (the ladder's HTTPS form); None = clone ``repo``.
    clone_url: str | None = None
    # Live clone progress and the scan phase, for a caller running registration as a job.
    progress: ProgressCallback | None = field(default=None, repr=False, compare=False)
    on_phase: PhaseCallback | None = field(default=None, repr=False, compare=False)


class CreateProjectStatus(StrEnum):
    """``CreateProjectResult.status``: drives the route's HTTP translation."""

    CREATED = "created"
    DUPLICATE = "duplicate"
    INVALID_REPO = "invalid_repo"
    CLONE_FAILED = "clone_failed"


@dataclass(frozen=True)
class CreateProjectResult:
    """Outcome of ``ProjectActions.create_project``. See ``CreateProjectStatus``."""
    status: CreateProjectStatus
    project_id: str | None = None
    scan_data: dict | None = None
    existing_project_id: str | None = None
    message: str = ""
    clone_error_kind: GitFailureKind | None = None
    clone_stderr: str = ""  # git's output for a CLONE_FAILED result; routes show its tail


class ProjectActions(Protocol):
    """Methods for project listing and metadata."""

    def list_projects(self, reports_dir: str, *, offset: int = 0, limit: int = 0) -> dict:
        """Return a dict with a 'projects' list for the given reports directory.

        *offset*/*limit* (both default 0, meaning "no pagination") request a
        single page; implementations may hydrate only that page's projects
        instead of the whole set (see ``ProjectsCache``).
        """
        ...

    def create_project(self, reports_dir: str, spec: NewProjectSpec) -> CreateProjectResult:
        """Register (clone if needed + scan) a new project.

        Owns duplicate detection, the clone/scan attempt, rollback of any
        partial project directory on failure, and the scan.json readback
        (with a zero-run fallback). See NewProjectSpec/CreateProjectResult.
        """
        ...

    def get_project_info(self, reports_dir: str, project: str) -> dict:
        """Return project metadata including discipline and available dimensions."""
        ...

    def update_project_path(self, reports_dir: str, project: str, new_path: str) -> bool:
        """Update the local filesystem path for a project. Return True on success."""
        ...

    def delete_project(self, reports_dir: str, project: str) -> bool:
        """Remove a project and all its report data. Return True on success."""
        ...

    def invalidate_projects_cache(self) -> None:
        """Drop any cached project list so the next listing re-reads from disk.

        Default is a no-op; providers that cache ``list_projects`` results
        (see ``ProjectsCache``) override this so registration is visible in
        an immediately-following listing.
        """


class ReportActions(Protocol):
    """Methods for reading evaluation reports and dashboards."""

    def get_dashboard(self, reports_dir: str, project: str, run: str) -> dict:
        """Return the dashboard payload for a specific project run."""
        ...

    def get_dashboard_overview(self, reports_dir: str, project: str, run: str) -> dict:
        """Return the dashboard payload without dimension bodies."""
        ...

    def get_accumulated(self, reports_dir: str, project: str, as_of: str | None) -> dict:
        """Return accumulated dimension data across all runs up to as_of."""
        ...

    def get_dimension_eval(
        self, reports_dir: str, project: str, run_id: str, dimension: str,
    ) -> ViolationResponse | dict | EvalPending | None:
        """Return parsed evaluation data for a single dimension in a run."""
        ...

    def get_violations(self, reports_dir: str, project: str, run_id: str) -> ViolationSummary:
        """Return aggregated violation summary for a run."""
        ...


class EvaluationActions(Protocol):
    """Methods for running and managing evaluations."""

    def start_evaluation(self, repo: str, reports_dir: str, options: EvaluationOptions) -> JobSnapshot:
        """Start an asynchronous evaluation job and return job metadata."""
        ...

    def get_evaluation_status(self, job_id: str, reports_dir: str | None = None) -> JobSnapshot | None:
        """Return current status of an evaluation job."""
        ...

    def in_memory_job(self, job_id: str) -> JobSnapshot | None:
        """Return the in-memory job view of *job_id*, never consulting the run index.

        None for an ``ext-`` id or an id the JobManager does not hold.
        """
        ...

    def cancel_evaluation(
        self, job_id: str, reports_dir: str | None = None,
        *, discard_partial: bool = False, wait_for_exit: bool = False,
    ) -> bool:
        """Cancel a running evaluation job. Return True on success.

        ``wait_for_exit`` returns only once the run's process is gone (and a
        keep-findings cancel has scored), for a caller about to shut down.

        When ``discard_partial`` is True, any in-flight dim's
        ``<dim>_queue.json`` and ``<dim>_fingerprint.json`` are deleted so
        the next run cannot resume from this run's partial state. Dims that
        already produced ``evaluation/<dim>.json`` are preserved — only
        unfinished ones are wiped.
        """
        ...

    # The protocol states the signature FsEvaluationMixin implements; the two
    # must match token for token, so this stub is a clone by design.
    # jscpd:ignore-start
    def list_evaluations(
        self,
        *,
        limit: int = 0,
        reports_dir: str | None = None,
        states: set[str] | None = None,
    ) -> list[JobSnapshot]:
        """Return evaluation jobs. If *states* is given, only jobs whose status
        is in the set are returned (e.g. {"running", "done"} to hide cancelled/failed)."""
        ...
    # jscpd:ignore-end

    def list_project_evaluations(self, project: str, reports_dir: str | None = None) -> list[JobSnapshot]:
        """One project's runs, newest first, reading only that project's run dirs."""
        ...

    def delete_evaluation(self, job_id: str, reports_dir: str | None = None) -> bool:
        """Delete a finished evaluation's on-disk artifacts and index row.
        Refuses to delete a running job (returns False). Returns True on success."""
        ...


class ToolingActions(Protocol):
    """Methods for browsing repos and discovering AI clients."""

    def browse_repo(self, path: str | None) -> dict:
        """List directories at the given path for repository browsing."""
        ...

    def browse_mkdir(self, parent: str, name: str) -> dict:
        """Create subdirectory *name* under *parent* (jailed to the home dir).

        Returns ``{"created": True, "path": ...}`` or an
        ``{"error", "error_code"}`` payload the route maps to HTTP."""
        ...

    def get_ai_clients(self) -> dict:
        """Return available AI CLI clients."""
        ...

    def get_client_models(self, client_id: str, *, refresh: bool = False) -> dict:
        """Return available models for an AI client; *refresh* skips any cached list."""
        ...


@runtime_checkable
class ActionProvider(ProjectActions, ReportActions, EvaluationActions, ToolingActions, Protocol):
    """Composite interface for all action providers (filesystem, API, etc.)."""
    ...
