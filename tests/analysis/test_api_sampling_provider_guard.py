"""The analysis layer refuses AI_SEED and AI_TEMPERATURE for a provider that
takes neither, so no way into the analysis other than ``quodeq evaluate``
(which refuses them first) sends them to a cloud API or keys the cache on them."""
from __future__ import annotations

import pytest

from ._run_env_api_harness import _run_api


@pytest.mark.parametrize("provider", ["openrouter", "custom"])
@pytest.mark.parametrize(("var", "raw", "words"), [
    ("AI_SEED", "42", "takes no seed"), ("AI_TEMPERATURE", "0.7", "takes no temperature"),
])
def test_a_provider_that_takes_none_is_refused_before_any_call(tmp_path, monkeypatch, provider, var, raw, words):
    monkeypatch.setenv(var, raw)
    with pytest.raises(ValueError, match=f"{var} is set, but {provider} {words}"):
        _run_api(tmp_path, provider=provider)


def test_the_run_s_provider_wins_over_the_env_s(tmp_path, monkeypatch):
    monkeypatch.setenv("AI_CMD", "ollama")
    monkeypatch.setenv("AI_SEED", "42")
    with pytest.raises(ValueError, match="openrouter takes no seed"):
        _run_api(tmp_path, provider="openrouter")


@pytest.mark.parametrize("provider", ["ollama", "llamacpp", "omlx"])
def test_a_local_model_server_takes_both(tmp_path, monkeypatch, provider):
    monkeypatch.setenv("AI_SEED", "42")
    monkeypatch.setenv("AI_TEMPERATURE", "0.7")
    call = _run_api(tmp_path, provider=provider)[0].calls[0]
    assert (call["seed"], call["temperature"]) == (42, 0.7)


def test_unset_is_fine_for_any_provider(tmp_path, monkeypatch):
    monkeypatch.delenv("AI_SEED", raising=False)
    monkeypatch.delenv("AI_TEMPERATURE", raising=False)
    call = _run_api(tmp_path, provider="openrouter")[0].calls[0]
    assert "seed" not in call and call["temperature"] == 0.1
