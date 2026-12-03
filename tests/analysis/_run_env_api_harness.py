"""The API-call harness of the run-environment tests: ``run_analysis`` driven
down the API path to a faked OpenAI-compatible client."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from quodeq.analysis.subprocess import AnalysisConfig, run_analysis

_FILES_MARK = "files: "
_OLLAMA = {"ollama": {"type": "api", "model": "m", "api_base": "http://localhost:11434/v1"}}
# A finding without its verbatim snippet: the answer is followed by a repair re-ask.
_SNIPPETLESS = json.dumps({"findings": [{
    "req": "B-2", "t": "violation", "file": "main.py", "line": 1,
    "severity": "minor", "w": "x", "reason": "r",
}]})


class _FakeClient:
    """OpenAI-compatible stand-in: records the constructor and create kwargs."""

    def __init__(self, responses: list[str | tuple[str, str]], **kwargs):
        self.kwargs = kwargs
        self.calls: list[dict] = []
        self._responses = responses
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        answer = self._responses[min(len(self.calls), len(self._responses)) - 1]
        content, finish_reason = answer if isinstance(answer, tuple) else (answer, "stop")
        msg = SimpleNamespace(content=content)
        return SimpleNamespace(choices=[SimpleNamespace(finish_reason=finish_reason, message=msg)])


def _prompt_naming_files(**kwargs) -> str:
    """The assembled prompt, reduced to the names of the files it carries."""
    return _FILES_MARK + ",".join(sorted(f.name for f in kwargs["source_files"]))


def call_files(call: dict) -> list[str]:
    """The files one recorded model call carried (its repair re-ask keeps the prompt)."""
    prompt = next(m["content"] for m in call["messages"] if m["content"].startswith(_FILES_MARK))
    return prompt[len(_FILES_MARK):].split(",")


def _run_api(
    tmp_path: Path, responses: list[str | tuple[str, str]] | None = None, provider: str = "ollama",
) -> list[_FakeClient]:
    """Drive ``run_analysis`` down the API path to the (faked) OpenAI client.

    *provider* names the run's provider; its config is the local Ollama one."""
    pytest.importorskip("openai", reason="requires the openai SDK")
    (tmp_path / "main.py").write_text("x = 1\n")
    built: list[_FakeClient] = []

    def factory(**kwargs):
        built.append(_FakeClient(responses or ['{"findings": []}'], **kwargs))
        return built[-1]

    cfg = AnalysisConfig(ai_cmd=provider, ai_model="m", jsonl_file=tmp_path / "e.jsonl")
    configs = {provider: _OLLAMA["ollama"]}
    with patch("quodeq.analysis.subprocess.get_provider_configs", return_value=configs), \
         patch("quodeq.analysis._api_batch.assemble_api_prompt", side_effect=_prompt_naming_files), \
         patch("openai.OpenAI", side_effect=factory):
        run_analysis(tmp_path, "unused", tmp_path / "s.stream", cfg)
    return built
