"""Write the run-level part of ``settings.json`` when an evaluation starts.

What the run was set up with after flags, environment and defaults were
resolved: provider, model, effort, temperature, seed, files per call, pool size, time limit, the strict exit
code and the quodeq version. What each model call sends is added later by
the analysis layer (``analysis/api_call_settings``), once the calls exist.
"""
from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import quodeq
from quodeq._cli_env import ENV_REQUIRE_COMPLETE, cli_environ, resolve_require_complete
from quodeq.analysis.effort import run_model_levels
from quodeq.analysis.runner import RunConfig
from quodeq.cli_research import is_research, research_settings
from quodeq.cli_server_queue import queued_server_key
from quodeq.core.run.settings import SOURCE_ENV, value_source
from quodeq.core.run.temperature import DEFAULT_TEMPERATURE, takes_temperature
from quodeq.data.fs.run_settings_store import write_run_settings
from quodeq.llm_bridge.thinking_levels import model_thinking_values
from quodeq.shared.constants import DEFAULT_TIME_LIMIT

_logger = logging.getLogger(__name__)

_ENV_TIME_LIMIT = ("QUODEQ_TIME_LIMIT", "QUODEQ_POOL_BUDGET")
_ENV_EFFORT = "AI_EFFORT"
_ENV_TEMPERATURE = "AI_TEMPERATURE"
_ENV_MODEL = "AI_MODEL"
_N_SUBAGENTS_FLAGS = ("--n-subagents", "--max-subagents")


def _flag_given(argv: Sequence[str], names: Sequence[str]) -> bool:
    """True when one of *names* is on the command line, as ``--x v`` or ``--x=v``."""
    return any(a in names or a.split("=", 1)[0] in names for a in argv)


def _run_temperature(provider: str | None, temperature: float | None) -> float | None:
    """The temperature the run's calls go out with: the one set, else the
    default, for a provider that takes one; None for any other (a CLI agent
    picks its own, and quodeq sends nothing)."""
    if not takes_temperature(provider):
        return None
    return DEFAULT_TEMPERATURE if temperature is None else temperature


def run_settings(
    args: argparse.Namespace, config: RunConfig, *, provider: str | None, model: str | None,
    env: Mapping[str, str] | None = None, argv: Sequence[str] | None = None,
) -> tuple[dict[str, Any], dict[str, str]]:
    """The run-level settings and where each came from (``flag``, ``env``, ``default``)."""
    environ = cli_environ(env)
    argv = sys.argv[1:] if argv is None else argv
    opts = config.options
    time_limit = opts.time_limit
    run = {
        "quodeq_version": quodeq.__version__,
        "provider": provider,
        "model": opts.ai_model or model,
        "subagent_model": opts.subagent_model,
        "effort": opts.ai_effort,
        "temperature": _run_temperature(provider, opts.ai_temperature),
        # None: no seed was set and the calls send none.
        "seed": opts.ai_seed,
        # None: not set, so the API path batches its calls as usual.
        "files_per_call": opts.files_per_call,
        "n_subagents": opts.max_subagents,
        # None means no limit was chosen: the default applies and the pool
        # may widen it (each widening lands in status.json's deadline_at).
        "time_limit_s": DEFAULT_TIME_LIMIT if time_limit is None else time_limit,
        "time_limit_auto": time_limit is None,
        "require_complete": resolve_require_complete(args, env=env),
        "clean_scan": not opts.incremental,
        "verify_findings": opts.verify_findings,
        "failure_streak_threshold": opts.failure_streak_threshold,
        "agent_failure_streak_limit": opts.agent_failure_streak_limit,
        "dimensions": list(opts.dimensions or []),
    }
    sources = {
        "model": value_source(flag=False, env=bool(environ.get(_ENV_MODEL))),
        "effort": value_source(flag=False, env=bool(environ.get(_ENV_EFFORT))),
        "temperature": value_source(flag=False, env=bool(environ.get(_ENV_TEMPERATURE, "").strip())),
        "n_subagents": value_source(flag=_flag_given(argv, _N_SUBAGENTS_FLAGS), env=False),
        "time_limit_s": value_source(
            flag=getattr(args, "pool_budget", None) is not None,
            env=any(environ.get(v) is not None for v in _ENV_TIME_LIMIT),
        ),
        "require_complete": value_source(
            flag=bool(getattr(args, "require_complete", False)), env=bool(environ.get(ENV_REQUIRE_COMPLETE)),
        ),
    }
    if opts.ai_seed is not None:
        # A seed has no default: its source is env, or it is absent.
        sources["seed"] = SOURCE_ENV
    if opts.files_per_call is not None:
        sources["files_per_call"] = SOURCE_ENV
    research_run, research_sources = research_settings(
        args, adaptive_retries=opts.adaptive_retries, stop_after_failures=opts.stop_after_failures,
        queued=is_research(args) and queued_server_key(provider) is not None)
    run.update(research_run)
    sources.update(research_sources)
    return run, sources


def record_run_settings(
    args: argparse.Namespace, config: RunConfig, run_dir: Path, *, provider: str | None, model: str | None,
    thinking_values: Callable[..., Sequence[object] | None] = model_thinking_values,
) -> None:
    """Write the run's settings record; a failed write is logged and the run goes on.

    *thinking_values* asks the model server which levels a model has
    (``llm_bridge``'s adapter; the test suite replaces it, see tests/conftest.py).
    """
    run, sources = run_settings(args, config, provider=provider, model=model)
    # What the effort was chosen from, per model the run calls: the model's
    # own levels when its server lists them (source "model"), else the provider's.
    opts = config.options
    run["effort_levels"] = [
        {"model": entry.model, "levels": list(entry.offered.levels), "source": entry.offered.source}
        for entry in run_model_levels(provider, opts.ai_model or model, opts.subagent_model, cli_environ(), thinking_values)
    ]
    try:
        write_run_settings(run_dir, run, sources)
    except (OSError, TypeError, ValueError) as exc:
        _logger.warning("Could not record the run settings in %s: %s", run_dir, exc)
