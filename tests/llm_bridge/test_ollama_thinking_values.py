"""Reading a model's thinking levels from Ollama's /api/show (fakes only, no server)."""
from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from quodeq.llm_bridge import get_ollama_thinking_values
from quodeq.llm_bridge.thinking_levels import model_thinking_values

_URLOPEN = "quodeq.llm_bridge._ollama.urllib.request.urlopen"


def _answer(body: dict) -> MagicMock:
    resp = MagicMock()
    resp.read.return_value = json.dumps(body).encode()
    resp.__enter__ = lambda s: s
    resp.__exit__ = MagicMock(return_value=False)
    return resp


@pytest.mark.parametrize(("body", "values"), [
    ({"capabilities": ["completion", "thinking"], "thinking": {"values": [False, True], "default": True}},
     [False, True]),
    ({"capabilities": ["completion", "thinking"], "thinking": {"values": [False, "low", "xhigh"]}},
     [False, "low", "xhigh"]),
    ({"capabilities": ["completion"]}, [False]),
    ({"capabilities": ["completion", "thinking"]}, None),
])
def test_show_answer_gives_the_model_values(body, values):
    with patch(_URLOPEN, return_value=_answer(body)) as urlopen:
        assert get_ollama_thinking_values("gemma", "http://localhost:11434") == values
    req = urlopen.call_args[0][0]
    assert (req.full_url, req.get_method(), json.loads(req.data)) == (
        "http://localhost:11434/api/show", "POST", {"model": "gemma"})


def test_an_unreachable_server_answers_none_and_says_so(caplog):
    with patch(_URLOPEN, side_effect=ConnectionRefusedError):
        assert get_ollama_thinking_values("gemma", "http://localhost:11434") is None
    assert "Could not read the thinking levels of gemma" in caplog.text


@pytest.mark.parametrize(("provider", "model"), [("omlx", "m"), ("llamacpp", "m"), ("ollama", None)])
def test_only_ollama_with_a_model_is_asked(provider, model):
    with patch("quodeq.llm_bridge.thinking_levels.get_ollama_thinking_values") as ask:
        assert model_thinking_values(provider, model) is None
    ask.assert_not_called()


def test_ollama_is_asked_at_the_base_the_run_posts_to():
    """The provider's api_base (ai_providers.json), one level above /v1."""
    with patch("quodeq.llm_bridge.thinking_levels.get_ollama_thinking_values", return_value=[False]) as ask:
        assert model_thinking_values("ollama", "m") == [False]
    ask.assert_called_once_with("m", "http://localhost:11434")
