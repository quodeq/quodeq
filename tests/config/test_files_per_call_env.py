"""QUODEQ_FILES_PER_CALL: read and checked in config/files_per_call_env.py;
the rule is core.run.files_per_call."""
from __future__ import annotations

import pytest

from quodeq.config.files_per_call_env import files_per_call, files_per_call_error

_VAR = "QUODEQ_FILES_PER_CALL"


class TestFilesPerCall:
    @pytest.mark.parametrize(("raw", "value"), [("1", 1), ("2", 2), (" 3 ", 3)])
    def test_counts_in_range_are_returned(self, raw, value):
        assert files_per_call({_VAR: raw}) == value

    @pytest.mark.parametrize("env", [{}, {_VAR: ""}, {_VAR: "  "}])
    def test_unset_or_blank_reads_as_none(self, env):
        assert files_per_call(env) is None

    @pytest.mark.parametrize("raw", ["0", "-1", "4", "1.5", "one", "+1", "9" * 5000])
    def test_a_set_value_that_is_not_a_count_raises(self, raw):
        with pytest.raises(ValueError, match="is not a file count"):
            files_per_call({_VAR: raw})


class TestFilesPerCallError:
    @pytest.mark.parametrize("raw", ["0", "4", "lots"])
    def test_set_but_invalid_names_the_variable_and_range(self, raw):
        message = files_per_call_error({_VAR: raw}, provider_type="api")
        assert message.startswith(f"{_VAR}={raw!r} is not a file count")
        assert "a whole number from 1 to 3" in message

    def test_a_cli_agent_is_refused_by_name(self):
        message = files_per_call_error({"AI_CMD": "claude", _VAR: "1"}, provider_type="cli")
        assert message.startswith(f"{_VAR} is set, but claude is a CLI agent")

    @pytest.mark.parametrize("env", [{}, {_VAR: ""}, {_VAR: "1"}, {_VAR: "3"}])
    def test_unset_blank_or_valid_is_fine_for_an_api_provider(self, env):
        assert files_per_call_error(env, provider_type="api") is None

    def test_unset_is_fine_for_a_cli_agent(self):
        assert files_per_call_error({"AI_CMD": "claude"}, provider_type="cli") is None
