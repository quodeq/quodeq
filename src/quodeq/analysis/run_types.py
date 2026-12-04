"""Shared types for the analysis layer — extracted to break circular dependencies.

``RunConfig``, ``AnalysisOptions``, and ``AnalysisContext`` are defined
here so that both ``runner.py`` and its helper modules (``_incremental``,
``_loops``, ``_backfill``, ``subagents/``) can import them without creating
mutual dependencies.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from quodeq.analysis._dimensions import DimensionsConfig
from quodeq.analysis._drop_stats import DropStatsCounter
from quodeq.analysis.dispatch_policy import DispatchPolicy, default_dispatch_policy
from quodeq.analysis.manifest import AnalysisTarget, SourceManifest
from quodeq.analysis._config import HeartbeatCallback
from quodeq.config.analysis_env import (
    AGENT_FAILURE_STREAK_DEFAULT, DEFAULT_MAX_DURATION_DEFAULT, DEFAULT_MAX_TURNS_DEFAULT,
    FAILURE_STREAK_THRESHOLD_DEFAULT,
)
from quodeq.config.paths import default_paths

if TYPE_CHECKING:
    from quodeq.analysis._command import CliMcpRegistry
    from quodeq.analysis.cache.dimension_helpers import ClassifyResult


def _new_mcp_registry() -> "CliMcpRegistry":
    """A fresh per-run registry. Imported here, not at module top:
    ``_command`` reaches ``analysis.cache``, which imports this module."""
    from quodeq.analysis._command import CliMcpRegistry  # noqa: PLC0415
    return CliMcpRegistry()


class ClassifyStash(NamedTuple):
    """One dimension's stashed classify result and the file list it covers."""
    files: tuple[str, ...]
    result: "ClassifyResult"


@dataclass
class AnalysisOptions:
    """Optional runtime settings for an evaluation run."""
    analysis_budget: str | None = None
    heartbeat_callback: HeartbeatCallback | None = None
    template_path: Path | None = None
    dimensions: list[str] | None = None
    max_turns: int | None = None
    max_duration: int | None = None
    max_subagents: int = 1
    subagent_model: str | None = None
    ai_model: str | None = None
    verify_findings: bool = True
    time_limit: int | None = None
    deadline_at: float | None = None
    # The whole-run deadline while ``deadline_at`` holds one dimension's slice
    # (set by ``_loops.run_incremental_loop``); None when nothing is sliced.
    # Only read to say which budget stopped a pool.
    run_deadline_at: float | None = None
    # Invoked with the new ISO deadline whenever the pool auto-scale ratchets
    # ``deadline_at`` forward — wired by the CLI layer to the lifecycle so
    # status.json (dashboard countdown, exit-reason labeling) follows.
    on_deadline_extended: Callable[[str], None] | None = None
    incremental: bool = True
    incremental_file_filter: set[str] | None = None
    dry_run: bool = False
    # PR diff mode: analyze only files changed since `diff_from`.
    # When set, skip_scoring is also set by the CLI layer so that fingerprint
    # persistence and scoring are suppressed — PR runs are evidence-only.
    diff_from: str | None = None
    skip_scoring: bool = False
    # Resolved once per run by the CLI (AI_CMD_PATH / QUODEQ_CACHE_ROOT) and
    # copied onto every AnalysisConfig; None leaves ``run_analysis`` to fill
    # them from its own environment.
    ai_cmd_path: str | None = None
    ai_effort: str | None = None
    # AI_TEMPERATURE, resolved by the CLI: part of the cache key. None is the
    # default temperature.
    ai_temperature: float | None = None
    # AI_SEED, resolved by the CLI: part of the cache key. None sends no seed.
    ai_seed: int | None = None
    # QUODEQ_FILES_PER_CALL, resolved by the CLI: part of the cache key when
    # it is not the default. None keeps the usual batching.
    files_per_call: int | None = None
    cache_root: Path | None = None
    # Consecutive `file_done: error` markers that trip the dim-runner's
    # circuit breaker. 0 disables. The CLI resolves the QUODEQ_FAILURE_STREAK
    # override into this field once per run.
    failure_streak_threshold: int = FAILURE_STREAK_THRESHOLD_DEFAULT
    # Consecutive whole-agent failures before the pool cancels the run
    # (QUODEQ_AGENT_FAILURE_STREAK, resolved by the CLI). 0 disables.
    agent_failure_streak_limit: int = AGENT_FAILURE_STREAK_DEFAULT
    # False: a cut-off answer is a recorded failure for its files, never
    # re-sent in smaller pieces or with thinking allowed, and no model's
    # thinking is switched on part way through the run.
    adaptive_retries: bool = True
    # False: files failing in a row never stop a dimension once a file of the
    # run was analysed; every file is tried. While nothing has succeeded the
    # breaker still stops the run (a dead server; ``cache.failure_breaker``).
    stop_after_failures: bool = True
    # Single-agent dimension ceilings when ``max_turns``/``max_duration`` are
    # unset (QUODEQ_DEFAULT_MAX_TURNS/DURATION, resolved by the CLI). Pool
    # agents never read them. A None duration is no cap (``--research``).
    default_max_turns: int = DEFAULT_MAX_TURNS_DEFAULT
    default_max_duration: int | None = DEFAULT_MAX_DURATION_DEFAULT


@dataclass
class RunConfig:
    """Configuration for a single evaluation run.

    ``run_dir`` is the per-run directory (``<reports>/<project>/<run_id>/``)
    and is the canonical anchor for run-level metadata: ``status.json``,
    ``dimensions.json``, ``run.log``, etc. ``work_dir`` is the per-run
    *evidence* subdir (typically ``<run_dir>/evidence/``), where per-dim
    JSONLs and the dispatch-keys sidecar live. The two are distinct and
    must not be confused -- the lifecycle context writes to ``run_dir``
    while the dispatcher writes to ``work_dir``.
    """
    src: Path
    language: str
    standards_dir: Path | None = None
    work_dir: Path | None = None
    run_dir: Path | None = None
    options: AnalysisOptions = field(default_factory=AnalysisOptions)
    manifest: SourceManifest | None = None
    dimensions_data: DimensionsConfig | None = None
    target: AnalysisTarget | None = None
    evaluators_dir: Path | None = None
    # Machine-local standards settings file for this run's project
    # (~/.quodeq/projects/<owner>/standards.json). Overrides are read from it;
    # None (tests, one-shot callers) means no overrides.
    standards_settings: Path | None = None
    # Prompts directory whose rules-bearing *.md files fold into cache
    # provenance (``prompts_hash``). Composition roots pass it explicitly;
    # the default keeps direct constructors (tests, one-shot callers) on the
    # same value they resolved implicitly before.
    prompts_dir: Path | None = field(default_factory=lambda: default_paths().prompts_dir)
    # Per-run stash for ``classify_files_via_cache``. The pipeline classifies
    # files twice per dim (once upfront in ``_persist_dim_estimates`` for the
    # dashboard's totals, once inside the dim runner for actual dispatch).
    # When this is set to a dict, ``classify_files_via_cache`` populates it
    # on the first call for a given dim and short-circuits the second call
    # when the file list still matches. ``None`` means "stashing disabled" —
    # tests and one-shot callers that construct a fresh RunConfig get the
    # original behaviour without any wiring.
    classify_stash: "dict[str, ClassifyStash] | None" = None
    # Per-request memo of file content hashes (path -> sha256) for one-shot
    # read-only callers that classify every dim in one go, like the /estimates
    # endpoint. ``None`` for pipeline runs: minutes pass between their
    # classifications, and a file edited in between must hash fresh.
    content_hash_memo: dict[str, str] | None = None
    # Explicit DispatchPolicy for this run. ``None`` means "resolve a fresh
    # live snapshot on demand" via :meth:`dispatch_policy` — see there for why that
    # resolution is deliberately NOT cached onto this field.
    dispatch: DispatchPolicy | None = None
    # Per-run drop-stats accumulator and CLI-MCP registration cache. Fields
    # (not module globals) so ``dataclasses.replace()`` copies and pool
    # worker threads of the SAME run share one owner each, while two
    # concurrent runs in one process stay isolated. Consumers that receive
    # no ``RunConfig`` (``run_config=None``) fall back to each owner's own
    # module-level default instead.
    # dim id -> whether the previous run's violations scored a queued file
    # (``analysis.file_order``). Set by the queue builder, read by the record.
    previous_run_ranked: dict[str, bool] = field(default_factory=dict, compare=False, repr=False)
    drop_counter: DropStatsCounter = field(default_factory=DropStatsCounter, compare=False, repr=False)
    mcp_registry: CliMcpRegistry = field(default_factory=_new_mcp_registry, compare=False, repr=False)

    def classify_cache(self, dim_id: str) -> "ClassifyStash | None":
        """This run's stashed classify result for *dim_id*, or None."""
        if self.classify_stash is None:
            return None
        return self.classify_stash.get(dim_id)

    def dispatch_policy(self) -> DispatchPolicy:
        """The DispatchPolicy for this run: the explicit override, or a
        fresh live snapshot.

        Deliberately NON-memoizing: caching the resolved snapshot back onto
        ``self.dispatch`` would leak a shared value across
        ``dataclasses.replace()`` copies of this RunConfig (replace() copies
        field VALUES, so a cached policy set on one copy would silently
        become "the" policy read by every later copy). The cost of
        rebuilding a plain-value snapshot per call is negligible next to an
        AI analysis run.
        """
        return self.dispatch or default_dispatch_policy()

    @property
    def ai_cmd(self) -> str:
        """The active AI provider id for this run (resolved dispatch policy)."""
        return self.dispatch_policy().ai_cmd

    @property
    def source_file_count(self) -> int:
        """Files the active provider can actually analyze.

        This is the coverage denominator (``coveragePct = files_read /
        source_file_count``). For API providers, files over the dispatch
        size cap can never be read, so counting them would pin coverage
        below 100% forever; they are excluded here to match what the
        queue/estimates enumerate. CLI providers have no cap and keep the
        raw manifest count.
        """
        if self.target:
            files, total = self.target.source_files, self.target.total_files
        elif self.manifest:
            files, total = self.manifest.source_files, self.manifest.total_files
        else:
            return 0
        policy = self.dispatch_policy()
        if not files or not policy.provider_is_api():
            return total
        dispatchable, _excluded = policy.split_api_dispatchable(self.src, files)
        return len(dispatchable)

    @property
    def source_line_count(self) -> int | None:
        """The project's source line count from the manifest, None when unmeasured.

        History for a later denominator study, recorded beside
        ``source_file_count``. Nothing in scoring reads it.
        """
        return self.manifest.total_lines if self.manifest else None


@dataclass(frozen=True)
class AnalysisContext:
    """Pre-loaded data reused across dimensions."""
    dimensions_data: DimensionsConfig
    date_str: str
    template: str
    subagent_template: str
    total: int
