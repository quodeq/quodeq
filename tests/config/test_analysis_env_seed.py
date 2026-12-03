"""AI_SEED: read and checked in config/analysis_env.py; the rule is core.run.seed."""
from __future__ import annotations

import pytest

from quodeq.config.analysis_env import ai_seed, ai_seed_error


class TestAiSeed:
    @pytest.mark.parametrize(("raw", "value"), [("0", 0), ("42", 42), (" 7 ", 7)])
    def test_whole_numbers_in_range_are_returned(self, raw, value):
        assert ai_seed({"AI_SEED": raw}) == value

    @pytest.mark.parametrize("env", [{}, {"AI_SEED": ""}, {"AI_SEED": "  "}])
    def test_unset_or_blank_reads_as_none(self, env):
        assert ai_seed(env) is None

    @pytest.mark.parametrize("raw", ["-1", "1.5", "lucky", "1_0", "+3", "4294967295"])
    def test_a_set_value_that_is_not_a_seed_raises(self, raw):
        with pytest.raises(ValueError, match="is not a seed"):
            ai_seed({"AI_SEED": raw})


class TestAiSeedError:
    @pytest.mark.parametrize("raw", ["lucky", "-1", "4294967295"])
    def test_set_but_invalid_names_the_variable_and_range(self, raw):
        message = ai_seed_error({"AI_CMD": "ollama", "AI_SEED": raw})
        assert message.startswith(f"AI_SEED={raw!r} is not a seed")
        assert "a whole number from 0 to 4294967294" in message

    @pytest.mark.parametrize("provider", ["claude", "codex", "openrouter", "custom"])
    def test_a_provider_without_a_seed_refuses_any_value(self, provider):
        message = ai_seed_error({"AI_CMD": provider, "AI_SEED": "42"})
        assert message.startswith(f"AI_SEED is set, but {provider} takes no seed")

    @pytest.mark.parametrize("provider", ["ollama", "llamacpp", "omlx"])
    def test_a_local_model_server_takes_a_valid_value(self, provider):
        assert ai_seed_error({"AI_CMD": provider, "AI_SEED": "42"}) is None

    @pytest.mark.parametrize("env", [{}, {"AI_SEED": ""}, {"AI_SEED": " "}])
    def test_unset_or_blank_is_fine_for_any_provider(self, env):
        assert ai_seed_error({"AI_CMD": "claude", **env}) is None
