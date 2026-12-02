"""The run settings record: redaction, sources and per-dimension changes."""
from __future__ import annotations

from quodeq.core.run.settings import (
    SETTINGS_SCHEMA_VERSION, new_record, redact_api_base, value_source, with_api_settings,
)


def test_redact_api_base_drops_credentials_and_query():
    url = "https://user:secret@example.test:8443/v1?key=abc#frag"
    assert redact_api_base(url) == "https://example.test:8443/v1"


def test_redact_api_base_keeps_a_plain_local_url():
    assert redact_api_base("http://localhost:11434/v1") == "http://localhost:11434/v1"


def test_value_source_prefers_the_flag_then_the_environment():
    assert [value_source(flag=True, env=True), value_source(flag=False, env=True),
            value_source(flag=False, env=False)] == ["flag", "env", "default"]


def test_new_record_carries_run_and_sources():
    record = new_record({"provider": "ollama"}, {"effort": "env"})
    assert record == {"schema_version": SETTINGS_SCHEMA_VERSION, "run": {"provider": "ollama"},
                      "sources": {"effort": "env"}}


def test_first_dimension_sets_the_call_settings():
    record = with_api_settings(new_record({}, {}), "security", {"max_tokens": 8192})
    assert record["api"] == {"max_tokens": 8192}


def test_same_settings_on_a_later_dimension_change_nothing():
    record = with_api_settings(None, "security", {"max_tokens": 8192})
    assert with_api_settings(record, "reliability", {"max_tokens": 8192}) is None


def test_a_later_dimension_records_only_what_differs():
    record = with_api_settings(None, "security", {"max_tokens": 8192, "reasoning_effort": "none"})
    updated = with_api_settings(record, "reliability", {"max_tokens": 8192, "reasoning_effort": "low"})
    assert updated["api"]["reasoning_effort"] == "none"
    assert updated["api_by_dimension"] == {"reliability": {"reasoning_effort": "low"}}
