"""``quodeq evaluate --research``: the research profile resolved onto the run's own settings.

The profile (``core/run/research``) is applied to the parsed arguments
before anything else looks at them, so the existing settings carry it:
``--clean-scan``, ``--require-complete``, ``--exclusive`` and the time limit
(none, unless ``--time-limit`` was given), and no cap on one dimension's
time on the single-agent path unless ``--max-duration`` was given. The two analysis switches it turns
off, adaptive retries and the stop after failures in a row, reach the
analysis through the run config (``_cli_run_config``).

What the profile filled in, rather than the user, is kept on the arguments
so the run's ``settings.json`` can say so (source ``research``).
"""
from __future__ import annotations

import argparse
from collections.abc import Mapping
from typing import Any

from quodeq._cli_env import ENV_MAX_DURATION, ENV_POOL_BUDGET, cli_environ
from quodeq.core.run.settings import SOURCE_FLAG
from quodeq.core.run.research import RESEARCH_FLAG, ResearchProfile, research_conflict, research_profile
from quodeq.shared.logging import log_warning

SOURCE_RESEARCH = "research"
# The arguments attribute listing the settings the profile filled in.
_FILLED_ATTR = "research_filled"
# The on/off flags the profile turns on (parser dest, also the settings key).
_PROFILE_FLAGS = ("clean_scan", "require_complete", "exclusive")
_ENV_TIME_LIMITS = ("QUODEQ_TIME_LIMIT", ENV_POOL_BUDGET)
_ENV_MAX_DURATIONS = (ENV_MAX_DURATION, "QUODEQ_DEFAULT_MAX_DURATION")
MAX_DURATION_KEY = "max_duration_s"


def is_research(args: argparse.Namespace) -> bool:
    """True for ``quodeq evaluate --research``."""
    return bool(getattr(args, "research", False))


def run_profile(args: argparse.Namespace) -> ResearchProfile | None:
    """The research profile when the run asked for it, else None."""
    return research_profile() if is_research(args) else None


def _fill(args: argparse.Namespace, dest: str, value: object, filled: list[str], key: str) -> None:
    """Set *dest* to *value* unless the user already asked for it."""
    current = getattr(args, dest, None)
    if current is None or current is False:
        setattr(args, dest, value)
        filled.append(key)


def _warn_ignored(env: Mapping[str, str] | None, names: tuple[str, ...], why: str) -> None:
    """Warn that the variables among *names* that are set do not apply to a research run."""
    ignored = [name for name in names if cli_environ(env).get(name) is not None]
    if ignored:
        log_warning(f"{', '.join(ignored)} is ignored by {RESEARCH_FLAG}: {why}")


def apply_research_profile(args: argparse.Namespace, env: Mapping[str, str] | None = None) -> str | None:
    """Resolve ``--research`` onto *args*; the error message when it cannot be, else None.

    A run without the flag is left exactly as it was.
    """
    if not is_research(args):
        return None
    conflict = research_conflict(vars(args))
    if conflict is not None:
        return f"Error: {conflict}"
    profile = research_profile()
    filled: list[str] = []
    for dest in _PROFILE_FLAGS:
        _fill(args, dest, getattr(profile, dest), filled, dest)
    if getattr(args, "pool_budget", None) is None:
        _warn_ignored(env, _ENV_TIME_LIMITS, "a research run has no time limit unless --time-limit is given.")
        args.pool_budget = profile.time_limit_s
        filled.append("time_limit_s")
    if getattr(args, "max_duration", None) is None:
        _warn_ignored(env, _ENV_MAX_DURATIONS,
                      "a research run has no cap on a dimension's time unless --max-duration is given.")
        filled.append(MAX_DURATION_KEY)
    setattr(args, _FILLED_ATTR, tuple(filled))
    return None


def research_settings(
    args: argparse.Namespace, *, adaptive_retries: bool, stop_after_failures: bool, queued: bool,
) -> tuple[dict[str, Any], dict[str, str]]:
    """The ``run`` keys and ``sources`` a research run adds to ``settings.json``.

    Empty for any other run, so its record stays as it was. ``exclusive`` is
    what the run gets: True only when *queued* (its provider's server goes
    through the model-server queue); a cloud API or a CLI agent is never queued.
    """
    if not is_research(args):
        return {}, {}
    run = {
        "research": True,
        "exclusive": queued and bool(getattr(args, "exclusive", False)),
        "adaptive_retries": adaptive_retries,
        "stop_after_failures": stop_after_failures,
        # The single-agent cap on one dimension's seconds; None: no cap.
        MAX_DURATION_KEY: getattr(args, "max_duration", None),
    }
    filled = getattr(args, _FILLED_ATTR, ())
    # A flag the user gave keeps the source a flag has; what the profile set is ``research``.
    sources = {key: SOURCE_FLAG for key in (*_PROFILE_FLAGS, MAX_DURATION_KEY) if key not in filled}
    sources.update({key: SOURCE_RESEARCH for key in (*filled, "adaptive_retries", "stop_after_failures")})
    return run, sources
