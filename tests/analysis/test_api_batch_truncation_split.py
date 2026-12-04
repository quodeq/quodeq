"""A batch whose answer was cut off by the output budget is sent again --
in smaller pieces, then with thinking allowed -- instead of failing every
file in it.

Driven through ``run_analysis`` down to a fake OpenAI client: each case
decides which calls come back truncated and reads the calls made and the
file markers written.
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from quodeq.analysis.run_types import AnalysisOptions, RunConfig
from quodeq.analysis.subagents.file_queue import FileQueue
from quodeq.data.fs.file_records_store import read_calls
from quodeq.analysis.subprocess import AnalysisConfig, run_analysis
from quodeq.shared import cancellation

pytest.importorskip("openai", reason="requires the openai SDK")

_API_BASE = "http://localhost:11434/v1"
_OFF, _LOW = "none", "low"
_FILE_BYTES = 100


class _FakeClient:
    """OpenAI-compatible stand-in whose answer to a batch is cut off when
    *truncates* says so for the batch's file names and thinking level."""

    def __init__(self, truncates, calls: list[tuple[list[str], str]]):
        self._truncates = truncates
        self._calls = calls
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def _create(self, **kwargs):
        names = kwargs["messages"][-1]["content"].split()
        effort = kwargs["extra_body"]["reasoning_effort"]
        self._calls.append((names, effort))
        reason = "length" if self._truncates(names, effort) else "stop"
        msg = SimpleNamespace(content='{"findings": []}')
        return SimpleNamespace(choices=[SimpleNamespace(finish_reason=reason, message=msg)])


def _run(
    tmp_path: Path, monkeypatch, count: int, files_per_batch: int, truncates, effort=None,
    *, adaptive_retries: bool = True, run_config: RunConfig | None = None,
):
    """Analyse *count* equally sized queued files (a dispatch call takes at
    most three); returns ``(calls made, {file: marker status})``, each call
    as ``(file names, thinking level)``.

    The model is named after the test's directory: what one test learns
    about a model must not reach the next.
    """
    repo = tmp_path / "repo"
    repo.mkdir(exist_ok=True)
    provider = {"ollama": {"type": "api", "model": tmp_path.name, "api_base": _API_BASE}}
    names = [f"f{i}.py" for i in range(count)]
    for name in names:
        (repo / name).write_text("x" * _FILE_BYTES)
    FileQueue(tmp_path / "q.json", names)
    monkeypatch.setenv("QUODEQ_MAX_API_PROMPT_CHARS", str(files_per_batch * _FILE_BYTES))
    jsonl = tmp_path / "e.jsonl"
    calls: list[tuple[list[str], str]] = []

    def prompt_of_names(*, source_files, **_kwargs):
        return " ".join(f.name for f in source_files)

    cfg = AnalysisConfig(
        ai_cmd="ollama", ai_model=tmp_path.name, jsonl_file=jsonl, dimension="security",
        queue_path=tmp_path / "q.json", max_files_per_agent=10, agent_id="a1", ai_effort=effort,
        adaptive_retries=adaptive_retries, run_config=run_config,
    )
    with patch("quodeq.analysis.subprocess.get_provider_configs", return_value=provider), \
         patch("quodeq.analysis._api_batch.assemble_api_prompt", side_effect=prompt_of_names), \
         patch("openai.OpenAI", side_effect=lambda **_kw: _FakeClient(truncates, calls)):
        run_analysis(repo, "unused", tmp_path / "s.stream", cfg)
    rows = [json.loads(ln) for ln in jsonl.read_text().splitlines() if ln] if jsonl.exists() else []
    markers = {r["file"]: r["status"] for r in rows if "_marker" in r}
    return calls, markers


def _batches(calls) -> list[list[str]]:
    return [names for names, _ in calls]


class TestTruncatedBatchesAreSplit:
    def test_clean_batches_are_sent_once(self, tmp_path, monkeypatch):
        calls, markers = _run(tmp_path, monkeypatch, 3, 2, lambda names, effort: False)
        assert calls == [(["f0.py", "f1.py"], _OFF), (["f2.py"], _OFF)]
        assert markers == {"f0.py": "ok", "f1.py": "ok", "f2.py": "ok"}

    def test_truncated_batch_is_resent_as_two_halves(self, tmp_path, monkeypatch):
        calls, _ = _run(tmp_path, monkeypatch, 3, 3, lambda names, effort: len(names) == 3)
        assert _batches(calls) == [["f0.py", "f1.py", "f2.py"], ["f0.py"], ["f1.py", "f2.py"]]

    def test_splits_down_to_single_files(self, tmp_path, monkeypatch):
        calls, _ = _run(tmp_path, monkeypatch, 3, 3, lambda names, effort: len(names) > 1)
        assert _batches(calls) == [
            ["f0.py", "f1.py", "f2.py"],
            ["f0.py"],
            ["f1.py", "f2.py"],
            ["f1.py"],
            ["f2.py"],
        ]

    def test_cancellation_stops_the_halves_too(self, tmp_path, monkeypatch):
        def truncate_then_cancel(names, effort):
            cancellation.request_cancel("test")
            return True

        try:
            calls, _ = _run(tmp_path, monkeypatch, 3, 3, truncate_then_cancel)
        finally:
            cancellation.reset()
        assert _batches(calls) == [["f0.py", "f1.py", "f2.py"]]

    def test_files_answered_after_a_split_are_ok_with_no_error_left_behind(
        self, tmp_path, monkeypatch,
    ):
        """The truncated attempt records nothing: an error marker there would
        count towards the failure breaker for files about to be sent again."""
        _, markers = _run(tmp_path, monkeypatch, 3, 3, lambda names, effort: len(names) == 3)
        assert markers == {"f0.py": "ok", "f1.py": "ok", "f2.py": "ok"}


def _only_without_thinking(names, effort):
    """A model that never finishes an answer with thinking off."""
    return effort == _OFF


class TestSingleFileIsRetriedWithThinking:
    def test_truncated_single_file_is_sent_once_more_with_thinking(self, tmp_path, monkeypatch):
        calls, markers = _run(tmp_path, monkeypatch, 1, 1, _only_without_thinking)
        assert calls == [(["f0.py"], _OFF), (["f0.py"], _LOW)]
        assert markers == {"f0.py": "ok"}

    def test_thinking_stays_on_once_it_worked(self, tmp_path, monkeypatch):
        """The files after the one that needed thinking are not sent with
        thinking off first."""
        calls, _ = _run(tmp_path, monkeypatch, 3, 1, _only_without_thinking)
        assert calls == [
            (["f0.py"], _OFF), (["f0.py"], _LOW), (["f1.py"], _LOW), (["f2.py"], _LOW),
        ]

    def test_the_next_dispatch_starts_with_thinking_on(self, tmp_path, monkeypatch):
        """A dimension's files arrive a few per dispatch call; what one call
        learned about the model carries over to the next."""
        _run(tmp_path, monkeypatch, 1, 1, _only_without_thinking)
        calls, _ = _run(tmp_path, monkeypatch, 1, 1, _only_without_thinking)
        assert calls == [(["f0.py"], _LOW)]

    def test_a_file_truncated_with_thinking_too_is_an_error_and_nothing_is_learned(
        self, tmp_path, monkeypatch,
    ):
        calls, markers = _run(tmp_path, monkeypatch, 2, 1, lambda names, effort: True)
        assert calls == [
            (["f0.py"], _OFF), (["f0.py"], _LOW), (["f1.py"], _OFF), (["f1.py"], _LOW),
        ]
        assert markers == {"f0.py": "error", "f1.py": "error"}

    def test_cancelled_run_skips_the_retry(self, tmp_path, monkeypatch):
        def truncate_then_cancel(names, effort):
            cancellation.request_cancel("test")
            return True

        try:
            calls, _ = _run(tmp_path, monkeypatch, 1, 1, truncate_then_cancel)
        finally:
            cancellation.reset()
        assert calls == [(["f0.py"], _OFF)]


class TestAnAskedEffortIsNeverRaised:
    def test_effort_none_keeps_thinking_off_for_a_cut_answer(self, tmp_path, monkeypatch):
        calls, markers = _run(tmp_path, monkeypatch, 1, 1, _only_without_thinking, effort=_OFF)
        assert calls == [(["f0.py"], _OFF)]
        assert markers == {"f0.py": "error"}

    def test_batches_are_still_split_at_the_asked_level(self, tmp_path, monkeypatch):
        calls, _ = _run(tmp_path, monkeypatch, 2, 2, lambda names, effort: len(names) > 1, effort="high")
        assert calls == [(["f0.py", "f1.py"], "high"), (["f0.py"], "high"), (["f1.py"], "high")]

    def test_what_default_learned_does_not_reach_an_asked_effort(self, tmp_path, monkeypatch):
        _run(tmp_path, monkeypatch, 1, 1, _only_without_thinking)
        calls, _ = _run(tmp_path, monkeypatch, 1, 1, _only_without_thinking, effort=_OFF)
        assert calls == [(["f0.py"], _OFF)]


def _research_run_config(tmp_path: Path) -> RunConfig:
    """A run with adaptive retries off and a run dir, so its calls are logged."""
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    options = AnalysisOptions(adaptive_retries=False, cache_root=tmp_path / "cache")
    return RunConfig(src=tmp_path / "repo", language="python", run_dir=run_dir, options=options)


class TestNoAdaptiveRetries:
    """With adaptive retries off a cut answer is a failure for its files, recorded like any other."""

    def test_a_cut_batch_is_not_sent_again(self, tmp_path, monkeypatch):
        calls, markers = _run(tmp_path, monkeypatch, 3, 3, lambda names, effort: len(names) == 3,
                              adaptive_retries=False)
        assert calls == [(["f0.py", "f1.py", "f2.py"], _OFF)]
        assert markers == {"f0.py": "error", "f1.py": "error", "f2.py": "error"}

    def test_a_cut_single_file_gets_no_thinking_retry(self, tmp_path, monkeypatch):
        calls, markers = _run(tmp_path, monkeypatch, 2, 1, _only_without_thinking, adaptive_retries=False)
        assert calls == [(["f0.py"], _OFF), (["f1.py"], _OFF)]
        assert markers == {"f0.py": "error", "f1.py": "error"}

    def test_what_an_adaptive_run_learned_is_not_applied(self, tmp_path, monkeypatch):
        _run(tmp_path, monkeypatch, 1, 1, _only_without_thinking)
        calls, _ = _run(tmp_path, monkeypatch, 1, 1, _only_without_thinking, adaptive_retries=False)
        assert calls == [(["f0.py"], _OFF)]

    def test_the_cut_call_is_logged_as_an_error_for_its_files(self, tmp_path, monkeypatch):
        config = _research_run_config(tmp_path)
        _run(tmp_path, monkeypatch, 2, 2, lambda names, effort: True, adaptive_retries=False, run_config=config)
        [call] = read_calls(config.run_dir, "security")
        assert (call["files"], call["status"], call["truncated"]) == (["f0.py", "f1.py"], "error", True)
