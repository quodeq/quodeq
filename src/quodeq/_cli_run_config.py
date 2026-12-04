"""Run-config assembly phases for ``cli_evaluation.build_run_config``.

Keeps the orchestrator a short list of phase calls: this module owns the
dimension filter, the flag/env-derived caps (``_RunLimits``) and the
``AnalysisOptions`` mapping. ``build_run_config`` itself stays in
``cli_evaluation`` because tests patch ``default_paths`` at that module's path.

Patch target note: the names below are looked up in THIS module's globals, so
tests patch ``quodeq._cli_run_config.<name>`` — ``cli_env_int``, ``no_verify``,
``resolve_time_limit``, ``default_dispatch_policy``,
``expand_dimension_aliases`` and ``AnalysisOptions``. ``cli_evaluation``
re-exports some of the same names for ``quodeq.cli``, but patching them there
does not reach this module.
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from quodeq.analysis.cache.local import default_cache_root
from quodeq.analysis.dimension_aliases import expand_dimension_aliases
from quodeq.analysis.dispatch_policy import DispatchPolicy, default_dispatch_policy
from quodeq.analysis.runner import AnalysisOptions
from quodeq.cli_research import run_profile
from quodeq.config.analysis_env import (
    FAILURE_STREAK_THRESHOLD_DEFAULT, agent_failure_streak_limit, ai_seed, ai_temperature,
    default_max_duration, default_max_turns, failure_streak_override,
)
from quodeq.config.files_per_call_env import FILES_PER_CALL_ENV, files_per_call, files_per_call_error
from quodeq.llm_bridge import get_provider_type
from quodeq.shared.csv_values import split_csv
from quodeq.shared.logging import log_info
from quodeq.shared.utils import get_ai_cmd, get_ai_cmd_path, get_ai_effort

from quodeq._cli_env import (
    ENV_MAX_DURATION,
    ENV_MAX_TURNS,
    cli_env_int,
    cli_environ,
    no_verify,
    resolve_time_limit,
)

if TYPE_CHECKING:
    # Annotation only — a runtime import would close the cycle, since
    # cli_evaluation imports this module.
    from quodeq.cli_evaluation import RunConfigLocals


def run_files_per_call_error(env: Mapping[str, str]) -> str | None:
    """Why the run's QUODEQ_FILES_PER_CALL cannot be used by its provider, or None.

    Unset or blank returns at once, so a run without the setting never looks
    up its provider's type here.
    """
    if not env.get(FILES_PER_CALL_ENV, "").strip():
        return None
    provider_type = get_provider_type(get_ai_cmd(dict(env)))
    return files_per_call_error(env, provider_type=provider_type)


@dataclass(frozen=True, slots=True)
class _RunLimits:
    """The caps and switches build_run_config reads off CLI flags and env."""
    max_turns: int | None
    max_duration: int | None
    max_subagents: int | None
    verify_findings: bool
    time_limit: int | None
    incremental: bool
    dry_run: bool
    dispatch_policy: DispatchPolicy
    ai_cmd_path: str | None
    ai_effort: str | None
    ai_temperature: float | None
    ai_seed: int | None
    files_per_call: int | None
    cache_root: Path
    failure_streak_threshold: int
    agent_failure_streak_limit: int
    default_max_turns: int
    default_max_duration: int | None
    adaptive_retries: bool = True
    stop_after_failures: bool = True


def resolve_limits(args: argparse.Namespace, env: dict[str, str] | None = None) -> _RunLimits:
    environ = cli_environ(env)
    profile = run_profile(args)
    return _RunLimits(
        max_turns=args.max_turns if args.max_turns is not None else cli_env_int(ENV_MAX_TURNS, None, env=env),
        max_duration=_max_duration(args, env, research=profile is not None),
        max_subagents=args.n_subagents,
        verify_findings=not no_verify(args, env=env),
        time_limit=resolve_time_limit(args, env=env),
        incremental=not (getattr(args, "clean_scan", False) or bool(getattr(args, "diff_from", None))),
        dry_run=getattr(args, "dry_run", False),
        dispatch_policy=default_dispatch_policy(env=environ),
        ai_cmd_path=get_ai_cmd_path(environ),
        ai_effort=get_ai_effort(environ),
        ai_temperature=ai_temperature(environ),
        ai_seed=ai_seed(environ),
        files_per_call=files_per_call(environ),
        cache_root=default_cache_root(environ),
        failure_streak_threshold=_failure_streak_threshold(environ),
        agent_failure_streak_limit=agent_failure_streak_limit(environ),
        default_max_turns=default_max_turns(environ),
        # A research run has no default cap on a dimension's time (None).
        default_max_duration=profile.max_duration_s if profile else default_max_duration(environ),
        adaptive_retries=profile.adaptive_retries if profile else True,
        stop_after_failures=profile.stop_after_failures if profile else True,
    )


def _max_duration(args: argparse.Namespace, env: dict[str, str] | None, *, research: bool) -> int | None:
    """--max-duration, else QUODEQ_MAX_DURATION; a research run reads only the flag."""
    if args.max_duration is not None or research:
        return args.max_duration
    return cli_env_int(ENV_MAX_DURATION, None, env=env)


def _failure_streak_threshold(environ: Mapping[str, str]) -> int:
    """QUODEQ_FAILURE_STREAK when set (negative clamps to 0 downstream), else the default."""
    override = failure_streak_override(environ)
    return FAILURE_STREAK_THRESHOLD_DEFAULT if override is None else override


def build_analysis_options(
    dimensions_filter: list[str] | None,
    resolved: RunConfigLocals,
    limits: _RunLimits,
) -> AnalysisOptions:
    return AnalysisOptions(
        ai_model=resolved.effective_ai_model,
        dimensions=dimensions_filter,
        max_turns=limits.max_turns,
        max_duration=limits.max_duration,
        max_subagents=limits.max_subagents,
        subagent_model=resolved.subagent_model,
        verify_findings=limits.verify_findings,
        time_limit=limits.time_limit,
        incremental=limits.incremental,
        incremental_file_filter=resolved.diff_files,
        dry_run=limits.dry_run,
        diff_from=resolved.diff_from,
        skip_scoring=resolved.skip_scoring,
        ai_cmd_path=limits.ai_cmd_path,
        ai_effort=limits.ai_effort,
        ai_temperature=limits.ai_temperature,
        ai_seed=limits.ai_seed,
        files_per_call=limits.files_per_call,
        cache_root=limits.cache_root,
        failure_streak_threshold=limits.failure_streak_threshold,
        agent_failure_streak_limit=limits.agent_failure_streak_limit,
        default_max_turns=limits.default_max_turns,
        default_max_duration=limits.default_max_duration,
        adaptive_retries=limits.adaptive_retries,
        stop_after_failures=limits.stop_after_failures,
    )


def dimensions_filter_for(args: argparse.Namespace) -> list[str] | None:
    expanded_dimensions = expand_dimension_aliases(args.dimensions)
    dimensions_filter = split_csv(expanded_dimensions) if expanded_dimensions else None
    log_info(f"Dimensions: {', '.join(dimensions_filter)}" if dimensions_filter else "Dimensions: all")
    return dimensions_filter


def standards_settings_for_run(evidence_dir: Path, src: Path, *, reports_root: Path) -> Path:
    """The run project's settings file, migrated from *src*'s legacy repo files on first use.

    *evidence_dir* is ``<reports>/<project>/<run>/evidence``, so the project
    id is its grandparent's name. *reports_root* is the LOCAL evaluations
    root: a scoped child resolves to its parent's file only from there, the
    same lookup the API and the assistant make.
    """
    from quodeq.data.fs.standards_prefs import project_settings_file  # noqa: PLC0415
    project_id = evidence_dir.parent.parent.name
    return project_settings_file(reports_root, project_id, repo_root=src)
