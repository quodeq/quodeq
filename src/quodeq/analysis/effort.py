"""The run's effort (AI_EFFORT) checked against its provider.

The rule itself is ``core.run.effort.effort_error``; this reads the
provider and effort the environment selects, for ``quodeq evaluate``'s
check before the run starts.
"""
from __future__ import annotations

from collections.abc import Mapping

from quodeq.analysis.provider_cache import get_provider_configs
from quodeq.core.run.effort import effort_error
from quodeq.shared.utils import get_ai_cmd, get_ai_effort

__all__ = ["effort_error", "run_effort_error"]


def run_effort_error(env: Mapping[str, str] | None = None) -> str | None:
    """The AI_EFFORT error for the provider *env* selects, with the value asked, or None."""
    environ = dict(env) if env is not None else None
    provider, effort = get_ai_cmd(environ), get_ai_effort(environ)
    error = effort_error(provider, effort, get_provider_configs())
    return f"AI_EFFORT={effort!r} for {provider}: {error}" if error else None
