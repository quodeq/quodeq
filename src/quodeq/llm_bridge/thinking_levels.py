"""The thinking values a model server says a model has.

Ollama lists them per model (``/api/show`` ``thinking.values``). The other
model servers (oMLX, llama.cpp) and the cloud providers do not, so for them
the answer is None and the provider's ``effort_levels`` apply.

The server asked is the one the run's calls go to: the provider's
``api_base`` in ``ai_providers.json`` (what ``analysis.subprocess`` posts
to), one level above its OpenAI-compatible ``/v1``.
"""
from __future__ import annotations

from quodeq.config.provider import Provider
from quodeq.llm_bridge._local_server import normalize_base
from quodeq.llm_bridge._ollama import get_ollama_thinking_values
from quodeq.llm_bridge._providers import get_provider_configs


def model_thinking_values(provider: str | None, model: str | None) -> list | None:
    """The thinking values *model* has on *provider*, or None when the provider
    cannot tell (or no model is chosen). An unreachable server is logged by
    the adapter and also answers None."""
    if provider != Provider.OLLAMA or not model:
        return None
    api_base = get_provider_configs().get(provider, {}).get("api_base")
    if not isinstance(api_base, str) or not api_base:
        return None
    return get_ollama_thinking_values(model, normalize_base(api_base))
