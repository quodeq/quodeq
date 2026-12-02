"""Whether a provider takes the effort a run asks for (pure).

Each provider lists its levels in ``ai_providers.json`` (``effort_levels``):
the CLI levels for a CLI, the thinking levels for a model server. The API
and ``quodeq evaluate`` both refuse any other level before the run starts,
so no run falls back to a level nobody asked for.
"""
from __future__ import annotations

from collections.abc import Mapping


def effort_error(provider: str | None, effort: str | None, provider_configs: Mapping[str, dict]) -> str | None:
    """Why *provider* cannot run at *effort*, or None when it can (or no effort is asked).

    The message names the accepted levels, never *effort*, so a caller can
    show it without echoing its input.
    """
    levels = provider_configs.get(provider or "", {}).get("effort_levels", ())
    if not effort or effort in levels:
        return None
    if levels:
        return f"Unsupported effort. This provider accepts: {', '.join(levels)}."
    return "This provider has no effort setting."
