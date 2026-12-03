"""QUODEQ_FILES_PER_CALL caps the files of every model call on the API path:
the first answer, the repair re-ask, the re-sent halves of a cut batch and the
retry of a cut answer. Unset (or 3), the batches are the ones made before the
count could be set."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from quodeq.analysis.cache import model_id_from
from quodeq.analysis.runner import AnalysisOptions
from quodeq.analysis.subprocess import (
    AnalysisConfig, batch_files_by_size, build_api_batch_context, gather_api_source_files,
)
from quodeq.analysis.subagents.file_queue import FileQueue

from ._run_env_api_harness import _SNIPPETLESS, _run_api, call_files

_VAR = "QUODEQ_FILES_PER_CALL"
_CUT = ('{"findings": [', "length")  # cut by the output budget every time


def _calls(tmp_path, monkeypatch, value, responses=None, extra=("b.py", "c.py")):
    if value is None:
        monkeypatch.delenv(_VAR, raising=False)
    else:
        monkeypatch.setenv(_VAR, value)
    monkeypatch.delenv("AI_EFFORT", raising=False)
    for name in extra:
        (tmp_path / name).write_text("y = 2\n")
    return [call for client in _run_api(tmp_path, responses) for call in client.calls]


class TestEveryCallCarriesAtMostTheCount:
    @pytest.mark.parametrize("value", [None, "3"])
    def test_unset_or_the_default_batch_as_before(self, tmp_path, monkeypatch, value):
        calls = _calls(tmp_path, monkeypatch, value)
        assert [call_files(c) for c in calls] == [["b.py", "c.py", "main.py"]]

    def test_one_sends_every_file_alone(self, tmp_path, monkeypatch):
        calls = _calls(tmp_path, monkeypatch, "1")
        assert sorted(call_files(c) for c in calls) == [["b.py"], ["c.py"], ["main.py"]]

    def test_two_never_puts_three_files_in_a_call(self, tmp_path, monkeypatch):
        calls = _calls(tmp_path, monkeypatch, "2")
        assert sorted(len(call_files(c)) for c in calls) == [1, 2]

    def test_with_one_the_repair_re_ask_carries_one_file(self, tmp_path, monkeypatch):
        calls = _calls(tmp_path, monkeypatch, "1", [_SNIPPETLESS], extra=())
        assert len(calls) == 2  # the answer, then the repair re-ask
        assert [call_files(c) for c in calls] == [["main.py"], ["main.py"]]

    def test_with_one_a_cut_answer_is_retried_with_one_file(self, tmp_path, monkeypatch):
        calls = _calls(tmp_path, monkeypatch, "1", [_CUT])
        assert len(calls) == 6  # each file: thinking off, then allowed
        assert {len(call_files(c)) for c in calls} == {1}

    def test_with_one_every_logged_call_names_one_file(self, tmp_path, monkeypatch):
        """What the run's call log is handed, cut answers and their retries included."""
        logged: list[list[str]] = []

        def log(request, *_args, **_kwargs):
            logged.append(list(request.source_file_paths))

        with patch("quodeq.analysis._api_runner.record_model_call", side_effect=log):
            calls = _calls(tmp_path, monkeypatch, "1", [_CUT])
        assert len(logged) == len(calls) == 6
        assert {len(files) for files in logged} == {1}

    def test_unset_a_cut_batch_is_still_re_sent_in_halves(self, tmp_path, monkeypatch):
        calls = _calls(tmp_path, monkeypatch, None, [_CUT])
        # all three, the first half (alone, then with thinking), the second half, then its halves
        assert [len(call_files(c)) for c in calls] == [3, 1, 1, 2, 1, 1, 1, 1]

    @pytest.mark.parametrize("raw", ["0", "4", "-1", "one", "9" * 5000])
    def test_a_value_that_is_not_a_count_fails_before_any_call(self, tmp_path, monkeypatch, raw):
        """The run start refuses it first; this is the backstop, never a quiet fallback."""
        monkeypatch.setenv(_VAR, raw)
        with pytest.raises(ValueError, match="is not a file count"):
            _run_api(tmp_path)


class _CountingQueue:
    def __init__(self) -> None:
        self.counts: list[int] = []

    def take(self, count, agent_id=""):
        self.counts.append(count)
        return []


@pytest.mark.parametrize(("cap", "max_files", "count"), [(None, 30, 3), (None, 2, 2), (1, 30, 1), (2, 30, 2)])
def test_the_queue_take_follows_the_cap(tmp_path, cap, max_files, count):
    queue_path = tmp_path / "q.json"
    queue_path.write_text("{}")
    fake = _CountingQueue()
    cfg = AnalysisConfig(queue_path=queue_path, agent_id="a", max_files_per_agent=max_files)
    gather_api_source_files(tmp_path, cfg, tmp_path / "e.jsonl", tmp_path / "s.stream",
                            queue_factory=lambda _p: fake, file_cap=cap)
    assert fake.counts == [count]


def test_the_cap_splits_a_size_budgeted_batch_by_count(tmp_path):
    files = []
    for name in "abcde":
        files.append(tmp_path / f"{name}.py")
        files[-1].write_text("x = 1\n")
    assert [len(b) for b in batch_files_by_size(files, 10_000)] == [5]
    assert [len(b) for b in batch_files_by_size(files, 10_000, 2)] == [2, 2, 1]
    assert [len(b) for b in batch_files_by_size(files, 10_000, 1)] == [1] * 5


def _model_calls_for_a_target(tmp_path, n_files: int, cap: int | None) -> int:
    """How many model calls the API path makes for *n_files* small files: every
    agent turn takes from the dimension's queue and sends its size-budgeted batches."""
    names = [f"f{i:02d}.py" for i in range(n_files)]
    for name in names:
        (tmp_path / name).write_text("x = 1\n")
    queue_path = tmp_path / "queue.json"
    FileQueue(queue_path, names)
    cfg = AnalysisConfig(queue_path=queue_path, agent_id="a", max_files_per_agent=n_files)
    calls = 0
    while (files := gather_api_source_files(
            tmp_path, cfg, tmp_path / "e.jsonl", tmp_path / "s.stream", file_cap=cap)) is not None:
        calls += len(batch_files_by_size(files, 30_000, cap))
    return calls


@pytest.mark.parametrize(("cap", "calls"), [(None, 17), (2, 25), (1, 50)])
def test_calls_for_a_fifty_file_target(tmp_path, cap, calls):
    assert _model_calls_for_a_target(tmp_path, 50, cap) == calls


@pytest.mark.parametrize("option", [None, 1, 2, 3])
@pytest.mark.parametrize("env_value", [None, "1", "3"])
def test_batching_and_cache_key_read_one_value(tmp_path, option, env_value):
    """A run with a RunConfig batches with the count its cache key names,
    whatever the process environment says; the two can never disagree."""
    (tmp_path / "main.py").write_text("x = 1\n")
    run_config = SimpleNamespace(options=AnalysisOptions(ai_model="m", files_per_call=option))
    cfg = AnalysisConfig(jsonl_file=tmp_path / "e.jsonl", run_config=run_config)
    env = {} if env_value is None else {_VAR: env_value}
    ctx = build_api_batch_context(tmp_path, cfg, env, tmp_path / "s.stream", overrides_loader=lambda _p: {})
    key = model_id_from(run_config)
    keyed_cap = int(key.rsplit("files_per_call=", 1)[1]) if "files_per_call=" in key else None
    assert ctx.file_cap == keyed_cap


def test_a_run_config_count_out_of_range_raises(tmp_path):
    run_config = SimpleNamespace(options=AnalysisOptions(files_per_call=4))
    cfg = AnalysisConfig(jsonl_file=tmp_path / "e.jsonl", run_config=run_config)
    with pytest.raises(ValueError, match="is not a file count"):
        build_api_batch_context(tmp_path, cfg, {}, tmp_path / "s.stream", overrides_loader=lambda _p: {})


def test_a_run_without_a_queue_is_marked_so_for_the_record(tmp_path):
    """The single-agent run gathers its files itself: the record must not claim a cap of 3."""
    (tmp_path / "main.py").write_text("x = 1\n")
    cfg = AnalysisConfig(jsonl_file=tmp_path / "e.jsonl")
    ctx = build_api_batch_context(tmp_path, cfg, {}, tmp_path / "s.stream", overrides_loader=lambda _p: {})
    assert (ctx.queued, ctx.files_per_call, ctx.file_cap) == (False, None, None)
