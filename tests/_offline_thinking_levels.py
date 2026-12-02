"""Autouse: no test asks a real Ollama for a model's thinking levels.

``quodeq evaluate`` records the levels each model offers on every Ollama run
(``cli_run_settings.record_run_settings``), and the effort checks ask when an
effort is set. Both go through ``llm_bridge.thinking_levels``, whose Ollama
call is replaced here by "the server cannot tell" (None), so a test reaches
no local server whatever the provider. A test that needs the model's levels
patches the same name with its own answer; the adapter's own tests call
``llm_bridge.get_ollama_thinking_values`` with ``urlopen`` faked.
"""
from __future__ import annotations

from collections.abc import Iterator

import pytest

from quodeq.llm_bridge import thinking_levels


@pytest.fixture(autouse=True)
def _offline_thinking_levels(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Answer every model-level lookup with None, without a request."""
    monkeypatch.setattr(thinking_levels, "get_ollama_thinking_values", lambda *_a, **_k: None)
    yield
