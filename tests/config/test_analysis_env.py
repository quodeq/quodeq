"""Accessors in config/analysis_env.py own the raw env read/parse only;
the business rules (clamping, fallbacks, scaling) stay with the callers."""
from __future__ import annotations

import pytest

from quodeq.config.analysis_env import (
    api_read_timeout_override,
    context_size_override,
    max_output_tokens_override,
    ai_temperature,
    ai_temperature_error,
)


class TestAiTemperature:
    @pytest.mark.parametrize(("raw", "value"), [("0", 0.0), ("0.7", 0.7), (" 1.5 ", 1.5), ("2", 2.0), (".5", 0.5), ("0.25", 0.25), ("1.", 1.0)])
    def test_numbers_in_range_are_returned(self, raw, value):
        assert ai_temperature({"AI_TEMPERATURE": raw}) == value

    @pytest.mark.parametrize("env", [{}, {"AI_TEMPERATURE": ""}, {"AI_TEMPERATURE": "  "}])
    def test_unset_or_blank_reads_as_none(self, env):
        assert ai_temperature(env) is None

    @pytest.mark.parametrize("raw", ["-0.1", "2.01", "nan", "inf", "warm", "0_1", "-0", "1e0", "0,5", "0.001", "0.7000001", "1e-05"])
    def test_a_set_value_that_is_not_a_temperature_raises(self, raw):
        with pytest.raises(ValueError, match="is not a temperature"):
            ai_temperature({"AI_TEMPERATURE": raw})

    def test_os_environ_fallback(self, monkeypatch):
        monkeypatch.setenv("AI_TEMPERATURE", "0.3")
        assert ai_temperature() == 0.3


class TestAiTemperatureError:
    @pytest.mark.parametrize("raw", ["warm", "-1", "2.01", "inf", "nan", "0_1", "-0"])
    def test_set_but_invalid_names_the_variable_and_range(self, raw):
        message = ai_temperature_error({"AI_CMD": "ollama", "AI_TEMPERATURE": raw})
        assert message.startswith(f"AI_TEMPERATURE={raw!r} is not a temperature")
        assert "from 0 to 2 with at most two decimals" in message

    @pytest.mark.parametrize("provider", ["claude", "codex", "openrouter", "custom"])
    def test_a_provider_without_a_temperature_refuses_any_value(self, provider):
        message = ai_temperature_error({"AI_CMD": provider, "AI_TEMPERATURE": "0.5"})
        assert message.startswith(f"AI_TEMPERATURE is set, but {provider} takes no temperature")

    @pytest.mark.parametrize("provider", ["ollama", "llamacpp", "omlx"])
    def test_a_local_model_server_takes_a_valid_value(self, provider):
        assert ai_temperature_error({"AI_CMD": provider, "AI_TEMPERATURE": "1.2"}) is None

    @pytest.mark.parametrize("env", [{}, {"AI_TEMPERATURE": ""}, {"AI_TEMPERATURE": " "}])
    def test_unset_or_blank_is_fine_for_any_provider(self, env):
        assert ai_temperature_error({"AI_CMD": "claude", **env}) is None


@pytest.mark.parametrize("accessor, var", [
    (max_output_tokens_override, "QUODEQ_MAX_OUTPUT_TOKENS"),
    (api_read_timeout_override, "QUODEQ_API_READ_TIMEOUT"),
    (context_size_override, "QUODEQ_CONTEXT_SIZE"),
])
class TestDigitParseOverrides:
    def test_unset_reads_as_none(self, accessor, var):
        assert accessor({}) is None

    def test_digits_parse(self, accessor, var):
        assert accessor({var: "123"}) == 123

    def test_zero_parses_as_zero_not_none(self, accessor, var):
        # 0 is a real value ("disable") — the caller owns what it means.
        assert accessor({var: "0"}) == 0

    def test_whitespace_is_stripped(self, accessor, var):
        assert accessor({var: " 42 "}) == 42

    @pytest.mark.parametrize("raw", ["", "  ", "-5", "12.5", "soon"])
    def test_non_digit_reads_as_unset(self, accessor, var, raw):
        assert accessor({var: raw}) is None

    def test_os_environ_fallback(self, accessor, var, monkeypatch):
        monkeypatch.setenv(var, "7")
        assert accessor() == 7
