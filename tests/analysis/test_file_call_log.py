"""The API runner's call log: one line per model call, in the run's file_records."""
from __future__ import annotations

from types import SimpleNamespace

from quodeq.analysis.file_call_log import record_model_call
from quodeq.core.run.file_outcomes import token_counts
from quodeq.data.fs.file_records_store import read_calls


def _request(run_dir, **overrides):
    values = {"run_config": SimpleNamespace(run_dir=run_dir), "dim_id": "security", "dimension": "security",
              "source_file_paths": ["a.py", "b.py"], "defer_truncated": False}
    values.update(overrides)
    return SimpleNamespace(**values)


def _outcome(**overrides):
    values = {"was_lossy": False, "truncated": False, "finish_reason": "stop", "duration_s": 4.2,
              "usage": SimpleNamespace(completion_tokens=300), "error": None,
              "drops": None, "findings": [], "repair": None, "cut": None}
    values.update(overrides)
    return SimpleNamespace(**values)


_CONFIG = SimpleNamespace(model="gemma", reasoning_effort="none")


def test_a_clean_call_is_logged_with_its_files_and_numbers(tmp_path):
    record_model_call(_request(tmp_path), _CONFIG, _outcome())
    (call,) = read_calls(tmp_path, "security")
    assert (call["files"], call["status"], call["finish_reason"]) == (["a.py", "b.py"], "ok", "stop")
    assert (call["duration_s"], call["usage"], call["reasoning_effort"]) == (4.2, {"completion_tokens": 300}, "none")


def test_a_cut_answer_that_will_be_sent_again_is_deferred(tmp_path):
    outcome = _outcome(was_lossy=True, truncated=True, finish_reason="length")
    record_model_call(_request(tmp_path, defer_truncated=True), _CONFIG, outcome)
    record_model_call(_request(tmp_path), _CONFIG, outcome)
    assert [c["status"] for c in read_calls(tmp_path, "security")] == ["deferred", "error"]


def test_a_fatal_provider_error_is_named(tmp_path):
    record_model_call(_request(tmp_path), _CONFIG, _outcome(was_lossy=True), SimpleNamespace(reason="quota"))
    assert read_calls(tmp_path, "security")[0]["fatal"] == "quota"


def test_a_call_outside_a_run_is_not_logged(tmp_path):
    record_model_call(_request(None), _CONFIG, _outcome())
    assert list(tmp_path.iterdir()) == []


def test_token_counts_reads_usage_and_reasoning_tokens():
    usage = SimpleNamespace(prompt_tokens=10, completion_tokens=20, total_tokens=30,
                            completion_tokens_details=SimpleNamespace(reasoning_tokens=5))
    assert token_counts(usage) == {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30,
                                   "reasoning_tokens": 5}
    assert token_counts(None) is None
    assert token_counts(SimpleNamespace()) is None


def test_a_repair_re_ask_is_counted_in_the_call_tokens(tmp_path):
    repair = {"duration_s": 1.5, "usage": SimpleNamespace(completion_tokens=40, prompt_tokens=900)}
    record_model_call(_request(tmp_path), _CONFIG, _outcome(repair=repair))
    (call,) = read_calls(tmp_path, "security")
    assert call["usage"] == {"completion_tokens": 340, "prompt_tokens": 900}
    assert call["repair"] == {"duration_s": 1.5, "usage": {"completion_tokens": 40, "prompt_tokens": 900}}
