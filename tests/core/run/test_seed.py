"""The seed rule: plain whole numbers in range, for the local model servers only."""
from __future__ import annotations

import pytest

from quodeq.core.run.seed import SEED_MAX, parse_seed, providers_text, range_text, takes_seed


@pytest.mark.parametrize(("raw", "value"), [("0", 0), ("42", 42), (" 9 ", 9), ("007", 7), (str(SEED_MAX), SEED_MAX)])
def test_plain_whole_numbers_in_range_are_seeds(raw, value):
    assert parse_seed(raw) == value


@pytest.mark.parametrize("raw", ["", " ", "-1", "+1", "1.0", "1e3", "1_000", "0x10", "seven", "٣", str(SEED_MAX + 1)])
def test_anything_else_is_not_a_seed(raw):
    assert parse_seed(raw) is None


def test_a_very_long_digit_string_is_not_a_seed_and_never_reaches_int():
    """int() refuses more than 4300 digits with an error of its own."""
    assert parse_seed("9" * 5000) is None
    assert parse_seed("0" * 5000 + "7") == 7


def test_the_upper_bound_leaves_llama_cpp_s_random_sentinel_out():
    """llama.cpp reads 0xFFFFFFFF as "pick a random seed", so it is never a fixed one."""
    assert SEED_MAX == 0xFFFFFFFF - 1


@pytest.mark.parametrize(("provider", "takes"), [
    ("ollama", True), ("llamacpp", True), ("omlx", True),
    ("claude", False), ("openrouter", False), ("custom", False), (None, False),
])
def test_only_the_local_model_servers_take_a_seed(provider, takes):
    assert takes_seed(provider) is takes


def test_messages_name_the_range_and_the_providers():
    assert range_text() == f"a whole number from 0 to {SEED_MAX}"
    assert providers_text() == "llamacpp, ollama, omlx"
