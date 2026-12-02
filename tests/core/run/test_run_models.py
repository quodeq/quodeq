"""The models a run calls, resolved once for the run, the effort check and settings.json."""
from __future__ import annotations

import pytest

from quodeq.core.run.run_models import pool_model, provider_model, run_models

_OLLAMA = {"model": "gemma4:26b"}


@pytest.mark.parametrize(("model", "cfg", "expected"), [
    ("qwen", _OLLAMA, "qwen"), (None, _OLLAMA, "gemma4:26b"), ("", _OLLAMA, "gemma4:26b"), (None, {}, None),
])
def test_the_provider_default_applies_when_no_model_is_chosen(model, cfg, expected):
    assert provider_model(model, cfg) == expected


@pytest.mark.parametrize(("args", "expected"), [
    (("sub", "env", "main"), "sub"), ((None, "env", "main"), "env"), ((None, None, "main"), "main"),
])
def test_the_pool_model_prefers_the_run_then_the_environment_then_the_run_model(args, expected):
    assert pool_model(*args) == expected


@pytest.mark.parametrize(("ai_model", "pool", "expected"), [
    (None, None, ("gemma4:26b",)), ("qwen", "qwen", ("qwen",)), ("qwen", "gemma", ("qwen", "gemma")),
    ("qwen", None, ("qwen", "gemma4:26b")),
])
def test_run_models_lists_each_model_once(ai_model, pool, expected):
    assert run_models(_OLLAMA, ai_model, pool) == expected
