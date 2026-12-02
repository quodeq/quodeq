"""Cut answers are kept under file_records, redacted and bounded, and measured on the call line."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

pytest.importorskip("openai", reason="requires the openai SDK")

from quodeq.analysis.api_call_evidence import cut_answer
from quodeq.analysis.cut_answer_log import STREAM_MAX_CHARS, cut_answer_fields
from quodeq.analysis.file_call_log import record_model_call
from quodeq.data.fs import file_records_store
from quodeq.data.fs.file_records_store import read_calls, write_cut_answer

_KEY = "AKIA" + "ABCDEFGHIJKLMNOP"  # an AWS access key id shape, split so no scanner flags this file


def _request(run_dir, files=("a.py",)):
    return SimpleNamespace(run_config=SimpleNamespace(run_dir=run_dir), dim_id="security", dimension="security",
                           source_file_paths=list(files), defer_truncated=False)


def _outcome(cut, **overrides):
    values = {"was_lossy": True, "truncated": True, "finish_reason": "length", "duration_s": 300.0,
              "usage": {"completion_tokens": 32768}, "error": None, "drops": None, "findings": [], "cut": cut,
              "repair": None}
    values.update(overrides)
    return SimpleNamespace(**values)


_CONFIG = SimpleNamespace(model="qwen", reasoning_effort="none")


def test_cut_answer_reads_text_and_separate_thinking():
    message = SimpleNamespace(content='{"findings": [', reasoning="let me think")
    assert cut_answer(SimpleNamespace(message=message), "length") == {"text": '{"findings": [', "reasoning": "let me think"}
    extra = SimpleNamespace(content=None, model_extra={"reasoning_content": "deep thought"})
    assert cut_answer(SimpleNamespace(message=extra), "length") == {"text": "", "reasoning": "deep thought"}
    assert cut_answer(SimpleNamespace(message=message), "stop") is None


def test_a_cut_single_file_call_is_kept_measured_and_called_runaway(tmp_path):
    loop = f"key {_KEY} again. " * 2000
    record_model_call(_request(tmp_path), _CONFIG, _outcome({"text": loop, "reasoning": "short thought"}))
    (line,) = read_calls(tmp_path, "security")
    assert line["runaway"] is True and line["tail_stream"] == "text" and line["tail_repetition"] >= 0.95
    cut = line["cut_answer"]
    assert cut["path"] == "file_records/security.cut/1.json" and "skipped" not in cut
    assert (cut["text_chars"], cut["reasoning_chars"], cut["clipped"]) == (len(loop), 13, False)
    kept = json.loads((tmp_path / cut["path"]).read_text())
    assert kept["files"] == ["a.py"] and kept["reasoning"] == "short thought" and kept["secrets_redacted"]
    assert _KEY not in kept["text"]  # the stored text is redacted like the code sent to the model


def test_a_cut_shared_call_is_not_a_runaway_and_numbers_go_up(tmp_path):
    for _ in range(2):
        record_model_call(_request(tmp_path, ("a.py", "b.py")), _CONFIG, _outcome({"text": "x", "reasoning": ""}))
    lines = read_calls(tmp_path, "security")
    assert [c["runaway"] for c in lines] == [False, False]
    assert [c["tail_repetition"] for c in lines] == [None, None]  # one character: not measurable
    assert [c["cut_answer"]["path"] for c in lines] == [
        "file_records/security.cut/1.json", "file_records/security.cut/2.json"]


def test_a_whole_answer_gets_only_the_runaway_flag(tmp_path):
    record_model_call(_request(tmp_path), _CONFIG, _outcome(None, truncated=False, was_lossy=False,
                                                            finish_reason="stop"))
    (line,) = read_calls(tmp_path, "security")
    assert line["runaway"] is False and "cut_answer" not in line and "tail_repetition" not in line


def test_long_streams_are_clipped_and_say_so(tmp_path):
    fields = cut_answer_fields(tmp_path, "security", ["a.py"], model="m", truncated=True,
                               cut={"text": "y" * (STREAM_MAX_CHARS + 10), "reasoning": ""})
    assert fields["cut_answer"]["clipped"] is True
    kept = json.loads((tmp_path / fields["cut_answer"]["path"]).read_text())
    assert kept["text_omitted_chars"] == 10 and len(kept["text"]) == STREAM_MAX_CHARS


def test_the_run_budget_stops_keeping_and_the_line_says_why(tmp_path, monkeypatch):
    monkeypatch.setattr(file_records_store, "CUT_ANSWERS_MAX_BYTES", 400)
    first = write_cut_answer(tmp_path, "security", {"text": "a" * 200})
    second = write_cut_answer(tmp_path, "maintainability", {"text": "b" * 300})
    assert first == ("file_records/security.cut/1.json", None)
    assert second == (None, "run_cap")
    fields = cut_answer_fields(tmp_path, "security", ["a.py"], model="m", truncated=True,
                               cut={"text": "c" * 300, "reasoning": ""})
    assert fields["cut_answer"]["path"] is None and fields["cut_answer"]["skipped"] == "run_cap"


def test_cut_answer_reads_thinking_from_a_real_sdk_completion():
    from openai.types.chat import ChatCompletion  # noqa: PLC0415 -- after the importorskip

    completion = ChatCompletion.model_validate({
        "id": "x", "object": "chat.completion", "created": 1, "model": "m",
        "choices": [{"index": 0, "finish_reason": "length",
                     "message": {"role": "assistant", "content": "", "reasoning": "thinking..."}}],
    })
    choice = completion.choices[0]
    assert cut_answer(choice, choice.finish_reason) == {"text": "", "reasoning": "thinking..."}
