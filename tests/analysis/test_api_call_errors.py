"""What a failed model call says about itself: kind of failure, time, reported tokens."""
from __future__ import annotations

import time
from types import SimpleNamespace

import httpx
import pytest

pytest.importorskip("openai", reason="requires the openai SDK")

import openai

from quodeq.analysis.api_call_evidence import call_error, error_usage, failed_call
from quodeq.analysis.file_call_log import record_model_call
from quodeq.data.fs.file_records_store import read_calls

_REQUEST = httpx.Request("POST", "http://localhost:11434/v1/chat/completions")


def _read_timeout():
    try:
        raise httpx.ReadTimeout("timed out", request=_REQUEST)
    except httpx.ReadTimeout as transport:
        exc = openai.APITimeoutError(request=_REQUEST)
        exc.__cause__ = transport
        return exc


def test_a_read_timeout_is_named_through_the_cause_chain():
    assert call_error(_read_timeout()) == {"class": "APITimeoutError", "timeout": True, "read_timeout": True}


def test_a_connect_timeout_is_a_timeout_but_not_a_read_timeout():
    info = call_error(httpx.ConnectTimeout("no route", request=_REQUEST))
    assert (info["class"], info["timeout"], info["read_timeout"]) == ("ConnectTimeout", True, False)


def test_an_error_body_with_usage_reports_its_tokens():
    body = {"usage": {"prompt_tokens": 900, "completion_tokens": 12, "total_tokens": True}}
    response = httpx.Response(500, request=_REQUEST, json=body)
    assert error_usage(openai.APIStatusError("no", response=response, body=body)) == {
        "prompt_tokens": 900, "completion_tokens": 12}
    assert error_usage(ValueError("x")) is None


def test_a_timed_out_call_line_has_duration_and_error(tmp_path):
    outcome = failed_call(_read_timeout(), time.monotonic() - 2.0)
    request = SimpleNamespace(run_config=SimpleNamespace(run_dir=tmp_path), dim_id="security",
                              dimension="security", source_file_paths=["a.py"], defer_truncated=False)
    record_model_call(request, SimpleNamespace(model="m", reasoning_effort="none"), outcome)
    (line,) = read_calls(tmp_path, "security")
    assert line["status"] == "error" and line["usage"] is None and line["drops"] is None
    assert line["duration_s"] >= 2.0 and line["error"]["read_timeout"] is True
