"""Evaluation pipeline execution — config building and running.

Input resolution lives in ``_cli_resolution.py``; run lifecycle (directory
setup, RunLifecycleContext wiring, cleanup) lives in ``_cli_lifecycle.py``;
env/argv helpers in ``_cli_env.py``; suppression-aware score printing lives
in ``_cli_scoring.py``; run_evaluate's --diff-from resolution and post-run
consolidation/SARIF finalization live in ``_cli_evaluate_finalize.py``;
``build_run_config``'s phase helpers live in ``_cli_run_config.py``;
``execute_pipeline`` and ``save_manifest`` live in
``_cli_pipeline_exec.py``. The lifecycle helpers receive this module's
patchable names as a ``LifecycleHooks`` bundle built here at call time
(see ``_lifecycle_hooks``).

Patch targets — patch a name where the code that calls it looks it up, not
where it happens to be re-exported:

- Called from THIS module, so ``quodeq.cli_evaluation.<name>`` works:
  ``default_paths``, ``get_ai_model``, ``subagent_model``, ``resolve_diff_files``,
  ``is_repo_url``, ``project_name_from_repo``, ``emit_marker``,
  ``cleanup_cloned_repo``, ``resolve_project_uuid`` and the ``evidence_rescore``
  pair.
- Read by ``_cli_pipeline_exec``: ``run``, ``run_full``, ``write_text``,
  ``load_params``, ``manifest_to_dict``. Patch
  ``quodeq._cli_pipeline_exec.<name>``.
- Read by ``_cli_run_config``: ``cli_env_int``, ``no_verify``,
  ``resolve_time_limit``, ``default_dispatch_policy``, ``expand_dimension_aliases``,
  ``AnalysisOptions``. Patch ``quodeq._cli_run_config.<name>``; patching them
  here is a silent no-op.
- ``cli_env_int``, ``no_verify``, ``subagent_model`` and the ``ENV_*`` constants
  are re-exported below only because ``quodeq.cli`` imports them from here.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import NamedTuple

from quodeq.config.paths import default_paths
from quodeq.analysis.runner import RunConfig
from quodeq.services.evidence_rescore import (  # noqa: F401 — facade patch targets
    rescore_dimension_from_evidence, score_dimension_from_evidence,
)
from quodeq.data.fs.project_resolver import resolve_project_uuid  # facade patch target
from quodeq.shared.logging import log_error, log_warning
from quodeq.shared.utils import get_ai_model, is_repo_url, project_name_from_repo  # facade patch targets
from quodeq.data.fs.repo_handler import cleanup_cloned_repo  # facade patch target
from quodeq.analysis.runner_markers import emit_marker  # facade patch target
from quodeq.analysis.prereqs import check_evaluate_prereqs
from quodeq.analysis.diff_resolver import resolve_diff_files  # facade patch target

# Re-export resolution / lifecycle / scoring helpers — keep the public API stable
from quodeq._cli_env import (  # noqa: F401 — ENV_*/cli_env_int/no_verify re-exported for quodeq.cli
    ENV_MAX_DURATION, ENV_MAX_TURNS, ENV_POOL_BUDGET,
    cli_env_int, cli_environ, no_verify, subagent_model,
)
from quodeq._cli_run_config import (
    build_analysis_options, dimensions_filter_for, resolve_limits, run_files_per_call_error,
    standards_settings_for_run,
)
from quodeq._cli_resolution import (  # noqa: F401
    ResolvedInputs, build_cli_manifest, cleanup_worktree, create_worktree,
    override_manifest_single_file,
    resolve_evaluation_inputs, resolve_language, resolve_repo,
    resolve_scope, resolve_single_file, filter_manifest_by_scope,
)
from quodeq import _cli_lifecycle
from quodeq._cli_lifecycle import (  # noqa: F401
    LifecycleHooks, record_deadline_if_hit, record_provider_fatal_if_cancelled,
)
from quodeq._cli_scoring import (  # noqa: F401
    dim_evidence_counts, format_adjusted_score, print_scores,
)
from quodeq._cli_evaluate_finalize import (  # noqa: F401
    apply_diff_from, finalize_run_evaluate, write_sarif_if_requested,
)
from quodeq._cli_pipeline_exec import execute_pipeline, save_manifest
from quodeq.analysis.effort import run_effort_error
from quodeq.config.analysis_env import ai_seed_error, ai_temperature_error
from quodeq.core.run.exit_code import RunExitCode
from quodeq.cli_server_queue import queue_args_error
from quodeq.cli_dry_run import is_dry_run, report_dry_run, route_dry_run_output
from quodeq.cli_research import apply_research_profile
from quodeq.llm_bridge.thinking_levels import model_thinking_values


class RunConfigLocals(NamedTuple):
    """The per-run scalars `build_run_config` resolves before assembling RunConfig.

    Named rather than a bare tuple so `_cli_run_config.build_analysis_options`
    reads them by attribute: reordering these fields can no longer silently
    swap, say, `diff_from` and `skip_scoring` at the call site.
    """
    effective_ai_model: str | None
    subagent_model: str | None
    diff_from: str | None
    diff_files: set[str] | None
    skip_scoring: bool


def _resolve_run_config_locals(
    args: argparse.Namespace, env: dict[str, str] | None,
) -> RunConfigLocals:
    """Resolve the per-run scalars build_run_config needs before assembling RunConfig."""
    ai_model = get_ai_model(env=env)
    subagent_model_val = subagent_model(env=env)
    effective_ai_model = ai_model or subagent_model_val

    diff_from = getattr(args, "diff_from", None)
    diff_files: set[str] | None = getattr(args, "_diff_files", None)
    skip_scoring = diff_from is not None
    return RunConfigLocals(
        effective_ai_model=effective_ai_model,
        subagent_model=subagent_model_val,
        diff_from=diff_from,
        diff_files=diff_files,
        skip_scoring=skip_scoring,
    )


def build_run_config(
    args: argparse.Namespace, *, inputs: ResolvedInputs, evidence_dir: Path,
    reports_root: Path, run_dir: Path | None = None, env: dict[str, str] | None = None,
) -> RunConfig:
    """Assemble a RunConfig from CLI args and resolved inputs.

    *reports_root* is the local evaluations root the run's standards
    settings resolve under (see ``standards_settings_for_run``).
    """
    standards_dir = default_paths().standards_dir
    dimensions_filter = dimensions_filter_for(args)
    resolved = _resolve_run_config_locals(args, env)
    limits = resolve_limits(args, env)

    return RunConfig(
        src=inputs.src,
        language=inputs.language,
        standards_dir=standards_dir if standards_dir.exists() else None,
        work_dir=evidence_dir,
        run_dir=run_dir,
        manifest=inputs.manifest,
        dimensions_data=inputs.dims_data,
        evaluators_dir=default_paths().evaluators_dir,
        prompts_dir=default_paths().prompts_dir,
        standards_settings=standards_settings_for_run(evidence_dir, inputs.src, reports_root=reports_root),
        options=build_analysis_options(dimensions_filter, resolved, limits),
        dispatch=limits.dispatch_policy,
    )


def _lifecycle_hooks() -> LifecycleHooks:
    """Bundle this module's globals for ``_cli_lifecycle``, resolved at call
    time so a patch on ``quodeq.cli_evaluation.<name>`` is what runs."""
    return LifecycleHooks(
        resolve_project_uuid=resolve_project_uuid,
        project_name_from_repo=project_name_from_repo,
        is_repo_url=is_repo_url,
        emit_marker=emit_marker,
        cleanup_cloned_repo=cleanup_cloned_repo,
        cleanup_worktree=cleanup_worktree,
        get_ai_model=get_ai_model,
        save_manifest=save_manifest,
        build_run_config=build_run_config,
        execute_pipeline=execute_pipeline,
    )


def setup_run_dirs(args: argparse.Namespace, src: Path) -> tuple[Path, Path, Path]:
    """Resolve project UUID and create evidence/evaluation directories."""
    return _cli_lifecycle.setup_run_dirs(args, src, _lifecycle_hooks())


def run_pipeline_with_cleanup(
    args: argparse.Namespace, inputs: ResolvedInputs, paths: tuple[Path, Path, Path],
) -> int:
    """Set up directories, build config, run the pipeline, and clean up cloned repos."""
    return _cli_lifecycle.run_pipeline_with_cleanup(args, inputs, paths, _lifecycle_hooks())


def _check_evaluate_args(args: argparse.Namespace) -> int | None:
    """Warn on deprecated flags and reject bad combinations or missing prereqs.

    Returns an exit code when the run cannot proceed, None when it can.
    """
    # --incremental is a deprecated no-op alias; incremental is already the default.
    if getattr(args, "legacy_incremental", False):
        log_warning(
            "--incremental is deprecated and will be removed in the next release. "
            "Incremental scans are now the default; use --clean-scan to force a "
            "full re-analysis."
        )

    if getattr(args, "clean_scan", False) and getattr(args, "diff_from", None):
        log_error(
            "Error: --clean-scan and --diff-from are mutually exclusive. "
            "--diff-from already produces evidence-only output for a specific "
            "ref; --clean-scan has no meaning in that mode."
        )
        return 1

    env = dict(cli_environ())
    # The models as build_run_config resolves them, so the check covers the
    # models the calls go to.
    run_locals = _resolve_run_config_locals(args, env)
    effort_error = run_effort_error(
        env, ai_model=run_locals.effective_ai_model, subagent_model=run_locals.subagent_model,
        thinking_values=model_thinking_values,
    )
    if effort_error is not None:
        # A bad argument, so argparse's code; never a run at another level.
        log_error(f"Error: {effort_error}")
        return RunExitCode.BAD_ARGUMENTS

    sampling_error = ai_temperature_error(env) or ai_seed_error(env) or run_files_per_call_error(env)
    if sampling_error is not None:
        log_error(f"Error: {sampling_error}")
        return RunExitCode.BAD_ARGUMENTS

    queue_error = queue_args_error(args)
    if queue_error is not None:
        log_error(queue_error)
        return RunExitCode.BAD_ARGUMENTS

    if not is_dry_run(args):
        try:
            check_evaluate_prereqs(env=cli_environ())
        except RuntimeError as exc:
            log_error(f"Error: {exc}")
            return 1
    return None


def run_evaluate(args: argparse.Namespace) -> int:
    """Run the evaluation pipeline."""
    research_error = apply_research_profile(args)
    if research_error is not None:
        log_error(research_error)
        return RunExitCode.BAD_ARGUMENTS
    early_exit = _check_evaluate_args(args)
    if early_exit is not None:
        return early_exit

    inputs = resolve_evaluation_inputs(args)
    if inputs is None:
        return 1

    diff_from_error = apply_diff_from(args, inputs, resolve_diff_files)
    if diff_from_error is not None:
        return diff_from_error

    route_dry_run_output(args)  # a dry run evaluates nothing: never into the evaluations folder
    try:
        paths = setup_run_dirs(args, inputs.src)
    except Exception:
        # Leave no worktree behind: the next run would refuse to re-create it.
        if inputs.worktree_dir and inputs.worktree_origin:
            cleanup_worktree(inputs.worktree_origin, inputs.worktree_dir)
        raise
    result = run_pipeline_with_cleanup(args, inputs, paths)
    _, _evidence_dir, evaluation_dir = paths
    exit_code = finalize_run_evaluate(args, evaluation_dir, result)
    if is_dry_run(args):
        report_dry_run(evaluation_dir.parent)
    return exit_code


_DIFF_EVAL_DEFAULT_TIME_LIMIT_S = 300  # CI diff review's own default; distinct from the CLI's DEFAULT_TIME_LIMIT


def run_diff_evaluation(
    src: str, *, base_ref: str, output_dir: Path,
    dimensions: str | None = None, time_limit: int = _DIFF_EVAL_DEFAULT_TIME_LIMIT_S,
) -> int:
    """Typed entry for CI review: evaluate *src* diffed against *base_ref*.

    The argv round-trip through the real parser stays inside the CLI package,
    so parser defaults remain single-sourced and callers (ci/) never
    fabricate presentation-layer input.
    """
    argv = ["evaluate", src, "--diff-from", base_ref, "--output", str(output_dir),
            "--time-limit", str(time_limit)]
    if dimensions:
        argv += ["--dimensions", dimensions]
    from quodeq.cli_parser import build_parser  # noqa: PLC0415
    return run_evaluate(build_parser().parse_args(argv))
