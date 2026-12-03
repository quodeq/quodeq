"""Project registry shapes: the stored metadata and the listing row built from it."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class ProjectMetadata:
    """Immutable metadata for a registered project (name, location, discipline)."""

    name: str
    parent: str | None = None
    display_name: str | None = None
    discipline: str | None = None
    path: str | None = None
    location: str | None = None


@dataclass(frozen=True, slots=True)
class ProjectEntry:
    """Immutable project listing entry with run statistics and latest scores."""

    id: str
    name: str
    parent: str | None = None
    display_name: str | None = None
    discipline: str | None = None
    path: str | None = None
    location: str | None = None
    scope_path: str | None = None
    runs_count: int = 0
    latest_run_id: str | None = None
    latest_done_run_id: str | None = None
    latest_date: str | None = None
    path_exists: bool | None = None
    files_count: int | None = None
    latest_grade: str | None = None
    latest_score: float | None = None
    # Shown dimensions whose score an incomplete run (files left unread)
    # supplied; the card marks its score partial when this is above 0.
    partial_dims: int = 0
    language_stats: dict[str, int] = field(default_factory=dict)
    scan_date: str | None = None
    total_files: int | None = None
    analyzed_files: int | None = None
    onboarding_completed_at: str | None = None
    origin_url: str | None = None
    summary_pending: bool = False
    # The local folder's checked-out branch (short sha when detached).
    branch: str | None = None
