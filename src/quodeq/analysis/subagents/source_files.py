"""Source file listing and filtering for subagent queues."""
from __future__ import annotations

from typing import NamedTuple

from quodeq.analysis.file_order import order_uses_previous_run
from quodeq.analysis.run_types import RunConfig
from quodeq.analysis.subagents.priority import PriorityContext, rank_files


class SourceListing(NamedTuple):
    """``list_source_files``'s answer, plus whether the previous run's
    violations scored any of the listed files (and so may have moved them)."""
    files: list[str]
    extensions: set[str]
    excluded: list[str]
    previous_run_ranked: bool = False


def _resolve_source_files(config: RunConfig) -> tuple[list[str], set[str]] | None:
    """Return (files, extensions) from the target or manifest, preferring the target.

    None when neither the target nor the manifest has source files.
    """
    for source in (config.target, config.manifest):
        if source is not None and source.source_files:
            extensions = set(source.language_stats.keys()) if source.language_stats else set()
            return source.source_files, extensions
    return None


def _resolve_priority_category(config: RunConfig) -> str | None:
    """Return the target/manifest category used to prioritize files, preferring the target."""
    if config.target and config.target.category:
        return config.target.category
    if config.manifest:
        return config.manifest.category
    return None


def list_source_files(
    config: RunConfig, dim_id: str, *, ignore_file_filter: bool = False,
    prioritize: bool = True,
) -> tuple[list[str], set[str], list[str]]:
    """List source files for the subagent queue from the target or manifest.

    Returns (files, extensions, excluded) or ([], set(), []) if none found.
    Files are returned in priority order (most important first), or in
    source order with ``prioritize=False``. Prioritizing reads every file and
    the git log but never adds or drops one, so callers that only count the
    files can skip it.

    ``excluded`` holds files the active provider can never dispatch (API
    size cap) — kept out of ``files`` so queues, estimates, and coverage
    denominators all agree with what the worker will actually send.
    """
    listing = list_queue_files(
        config, dim_id, ignore_file_filter=ignore_file_filter, prioritize=prioritize,
    )
    return listing.files, listing.extensions, listing.excluded


def list_queue_files(
    config: RunConfig, dim_id: str, *, ignore_file_filter: bool = False,
    prioritize: bool = True,
) -> SourceListing:
    """``list_source_files`` with ``previous_run_ranked``: True only when the
    previous run's violations scored at least one listed file."""
    resolved = _resolve_source_files(config)
    if resolved is None:
        return SourceListing([], set(), [])
    files, extensions = resolved

    excluded: list[str] = []
    policy = config.dispatch_policy()
    if policy.provider_is_api():
        files, excluded = policy.split_api_dispatchable(config.src, files)
        if not files:
            return SourceListing([], extensions, excluded)

    scored_by_previous_run: frozenset[str] = frozenset()
    if prioritize:
        evidence_dir = config.work_dir or config.src
        ranked = rank_files(
            files, config.src, dim_id,
            context=PriorityContext(
                category=_resolve_priority_category(config),
                language=config.language,
                evidence_dir=evidence_dir,
                config=config,
                use_previous_run=order_uses_previous_run(config.options),
            ),
        )
        files, scored_by_previous_run = ranked.files, ranked.previous_run_scored

    # Incremental mode: filter to only changed + dependent files
    if not ignore_file_filter and config.options.incremental_file_filter is not None:
        filter_set = config.options.incremental_file_filter
        files = [f for f in files if f in filter_set]

    return SourceListing(
        files, extensions, excluded,
        previous_run_ranked=any(f in scored_by_previous_run for f in files),
    )
