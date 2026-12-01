"""A batch whose answer was cut off by the output budget is sent again in
smaller pieces instead of failing every file in it.

Driven through ``run_analysis`` down to a fake OpenAI client: each case
decides which batches come back truncated and reads the calls made and the
file markers written.
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from quodeq.analysis.subagents.file_queue import FileQueue
from quodeq.analysis.subprocess import AnalysisConfig, run_analysis
from quodeq.shared import cancellation

pytest.importorskip("openai", reason="requires the openai SDK")

_OLLAMA = {"ollama": {"type": "api", "model": "m", "api_base": "http://localhost:11434/v1"}}
_FILE_BYTES = 100


class _FakeClient:
    """OpenAI-compatible stand-in whose answer to a batch is cut off when
    *truncates* says so for the batch's file names."""

    def __init__(self, truncates, calls: list[list[str]]):
        self._truncates = truncates
        self._calls = calls
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def _create(self, **kwargs):
        names = kwargs["messages"][-1]["content"].split()
        self._calls.append(names)
        reason = "length" if self._truncates(names) else "stop"
        msg = SimpleNamespace(content='{"findings": []}')
        return SimpleNamespace(choices=[SimpleNamespace(finish_reason=reason, message=msg)])


def _run(tmp_path: Path, monkeypatch, count: int, files_per_batch: int, truncates):
    """Analyse *count* equally sized queued files (a dispatch call takes at
    most three); returns ``(batches sent, {file: marker status})``."""
    repo = tmp_path / "repo"
    repo.mkdir()
    names = [f"f{i}.py" for i in range(count)]
    for name in names:
        (repo / name).write_text("x" * _FILE_BYTES)
    FileQueue(tmp_path / "q.json", names)
    monkeypatch.setenv("QUODEQ_MAX_API_PROMPT_CHARS", str(files_per_batch * _FILE_BYTES))
    jsonl = tmp_path / "e.jsonl"
    calls: list[list[str]] = []

    def prompt_of_names(*, source_files, **_kwargs):
        return " ".join(f.name for f in source_files)

    cfg = AnalysisConfig(
        ai_cmd="ollama", ai_model="m", jsonl_file=jsonl, dimension="security",
        queue_path=tmp_path / "q.json", max_files_per_agent=10, agent_id="a1",
    )
    with patch("quodeq.analysis.subprocess.get_provider_configs", return_value=_OLLAMA), \
         patch("quodeq.analysis._api_batch.assemble_api_prompt", side_effect=prompt_of_names), \
         patch("openai.OpenAI", side_effect=lambda **_kw: _FakeClient(truncates, calls)):
        run_analysis(repo, "unused", tmp_path / "s.stream", cfg)
    rows = [json.loads(ln) for ln in jsonl.read_text().splitlines() if ln] if jsonl.exists() else []
    markers = {r["file"]: r["status"] for r in rows if "_marker" in r}
    return calls, markers


class TestTruncatedBatchesAreSplit:
    def test_clean_batches_are_sent_once(self, tmp_path, monkeypatch):
        calls, markers = _run(tmp_path, monkeypatch, 3, 2, lambda names: False)
        assert calls == [["f0.py", "f1.py"], ["f2.py"]]
        assert markers == {"f0.py": "ok", "f1.py": "ok", "f2.py": "ok"}

    def test_truncated_batch_is_resent_as_two_halves(self, tmp_path, monkeypatch):
        calls, _ = _run(tmp_path, monkeypatch, 3, 3, lambda names: len(names) == 3)
        assert calls == [["f0.py", "f1.py", "f2.py"], ["f0.py"], ["f1.py", "f2.py"]]

    def test_splits_down_to_single_files(self, tmp_path, monkeypatch):
        calls, _ = _run(tmp_path, monkeypatch, 3, 3, lambda names: len(names) > 1)
        assert calls == [
            ["f0.py", "f1.py", "f2.py"],
            ["f0.py"],
            ["f1.py", "f2.py"],
            ["f1.py"],
            ["f2.py"],
        ]

    def test_cancellation_stops_the_halves_too(self, tmp_path, monkeypatch):
        def truncate_then_cancel(names):
            cancellation.request_cancel("test")
            return True

        try:
            calls, _ = _run(tmp_path, monkeypatch, 3, 3, truncate_then_cancel)
        finally:
            cancellation.reset()
        assert calls == [["f0.py", "f1.py", "f2.py"]]


class TestWhatASplitBatchRecords:
    def test_files_answered_after_a_split_are_ok_with_no_error_left_behind(
        self, tmp_path, monkeypatch,
    ):
        """The truncated attempt records nothing: an error marker there would
        count towards the failure breaker for files about to be sent again."""
        _, markers = _run(tmp_path, monkeypatch, 3, 3, lambda names: len(names) == 3)
        assert markers == {"f0.py": "ok", "f1.py": "ok", "f2.py": "ok"}

    def test_a_single_file_that_is_still_truncated_is_an_error(self, tmp_path, monkeypatch):
        calls, markers = _run(tmp_path, monkeypatch, 2, 2, lambda names: "f0.py" in names)
        assert calls == [["f0.py", "f1.py"], ["f0.py"], ["f1.py"]]
        assert markers == {"f0.py": "error", "f1.py": "ok"}
