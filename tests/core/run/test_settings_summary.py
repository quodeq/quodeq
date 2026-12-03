"""The read rule for what a run was made with (core/run/settings_summary)."""
from __future__ import annotations

from quodeq.core.run.settings_summary import RunSettingsSummary, settings_wire, summarize_run_settings


def _record(**run: object) -> dict:
    base = {"provider": "ollama", "model": "qwen3:8b", "subagent_model": None, "effort": "low", "temperature": 0.3}
    return {
        "schema_version": 1,
        "run": {**base, **run},
        "sources": {"model": "env", "effort": "env", "temperature": "env"},
        "api": {"model": "qwen3:8b", "temperature": 0.3, "reasoning_effort": "low", "enable_thinking": True},
    }


def test_a_new_run_reads_its_provider_model_effort_and_temperature() -> None:
    assert summarize_run_settings(_record()) == RunSettingsSummary(
        provider="ollama", models=("qwen3:8b",), effort="low", thinking=True,
        temperature=0.3, temperature_default=False, effort_asked="low",
    )


def test_a_run_with_no_record_has_no_summary() -> None:
    assert (summarize_run_settings(None), summarize_run_settings({}), settings_wire(None)) == (None, None, {})


def test_a_run_with_a_pool_model_keeps_both_models() -> None:
    record = _record(effort_levels=[
        {"model": "qwen3:8b", "levels": ["none"], "source": "model"},
        {"model": "gemma4:26b", "levels": ["none"], "source": "model"},
    ])
    assert summarize_run_settings(record).models == ("qwen3:8b", "gemma4:26b")


def test_without_effort_levels_the_subagent_model_still_counts() -> None:
    assert summarize_run_settings(_record(subagent_model="gemma4:26b")).models == ("qwen3:8b", "gemma4:26b")


def test_thinking_is_unknown_when_dimensions_differ() -> None:
    record = {**_record(), "api_by_dimension": {"security": {"enable_thinking": False}}}
    assert summarize_run_settings(record).thinking is None


def test_the_default_temperature_says_so() -> None:
    record = _record(temperature=0.1)
    record["api"]["temperature"] = 0.1
    record["sources"]["temperature"] = "default"
    wire = settings_wire(summarize_run_settings(record))["settings"]
    assert (wire["temperature"], wire["temperatureDefault"]) == (0.1, True)


def test_a_cli_provider_carries_no_temperature() -> None:
    wire = settings_wire(summarize_run_settings(_record(provider="claude", temperature=None)))["settings"]
    assert ("temperature" in wire, wire["provider"], wire["effort"]) == (False, "claude", "low")


def test_a_record_from_before_the_run_temperature_falls_back_to_what_was_sent() -> None:
    record = _record()
    del record["run"]["temperature"]
    summary = summarize_run_settings(record)
    assert (summary.temperature, summary.temperature_default) == (0.3, False)


def test_temperatures_that_differ_between_dimensions_are_listed_not_picked() -> None:
    record = {**_record(), "api_by_dimension": {"security": {"temperature": 0.7}}}
    wire = settings_wire(summarize_run_settings(record))["settings"]
    assert ("temperature" in wire, wire["temperatures"]) == (False, [0.3, 0.7])


def test_efforts_that_differ_between_dimensions_are_listed_not_picked() -> None:
    record = {**_record(), "api_by_dimension": {"security": {"reasoning_effort": "high"}}}
    wire = settings_wire(summarize_run_settings(record))["settings"]
    assert (wire["effort"], wire["efforts"], "effortAsked" in wire) == (None, ["low", "high"], False)


def test_a_model_a_dimension_sent_is_listed_too() -> None:
    record = {**_record(), "api_by_dimension": {"security": {"model": "gemma4:26b"}}}
    assert summarize_run_settings(record).models == ("qwen3:8b", "gemma4:26b")


def test_the_level_sent_wins_over_the_level_asked() -> None:
    record = _record(effort=None)
    record["api"].update(reasoning_effort="none", enable_thinking=False)
    wire = settings_wire(summarize_run_settings(record))["settings"]
    assert (wire["effort"], wire["effortAsked"], wire["thinking"]) == ("none", None, False)


def test_a_record_without_a_model_lists_none() -> None:
    record = {"run": {"provider": "claude", "model": None, "subagent_model": None, "effort": None}}
    wire = settings_wire(summarize_run_settings(record))["settings"]
    assert wire == {"provider": "claude", "models": [], "effort": None}
