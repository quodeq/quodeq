"""load_ollama_model: one generate request with no prompt, never raises."""
from __future__ import annotations

import json
import urllib.error

from quodeq.llm_bridge import load_ollama_model


class _Resp:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return b"{}"


def test_posts_the_model_to_the_native_endpoint(monkeypatch):
    seen = {}

    def fake_urlopen(req, timeout):
        seen["url"], seen["body"], seen["timeout"] = req.full_url, json.loads(req.data), timeout
        return _Resp()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    took = load_ollama_model("http://localhost:11434/v1", "gemma4:26b-mlx", timeout_s=9)
    assert took is not None and took >= 0
    assert seen == {"url": "http://localhost:11434/api/generate", "body": {"model": "gemma4:26b-mlx"}, "timeout": 9}


def test_a_failed_load_returns_none(monkeypatch):
    def refuse(req, timeout):
        raise urllib.error.URLError("refused")

    monkeypatch.setattr("urllib.request.urlopen", refuse)
    assert load_ollama_model("http://localhost:11434/v1", "m") is None
    assert load_ollama_model("file:///etc/passwd", "m") is None


def test_an_unsafe_url_is_refused_before_any_request(monkeypatch):
    sent = []
    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout: sent.append(req) or _Resp())
    assert load_ollama_model("file:///etc/passwd", "m") is None
    assert sent == []
