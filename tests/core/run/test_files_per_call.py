"""The files-per-call rule: plain whole numbers from 1 to 3, for API providers only."""
from __future__ import annotations

import pytest

from quodeq.core.run.files_per_call import (
    DEFAULT_FILES_PER_CALL, FILES_PER_CALL_MAX, call_file_cap, call_file_limit, is_files_per_call,
    parse_files_per_call, range_text, takes_files_per_call,
)


@pytest.mark.parametrize(("value", "queued", "limit"), [
    (None, True, 3), (3, True, 3), (1, True, 1), (None, False, None), (3, False, None), (2, False, 2),
])
def test_the_recorded_limit_is_the_one_that_applies(value, queued, limit):
    assert call_file_limit(value, queued=queued) == limit


@pytest.mark.parametrize(("raw", "value"), [("1", 1), ("2", 2), ("3", 3), (" 1 ", 1), ("01", 1)])
def test_plain_whole_numbers_in_range_are_counts(raw, value):
    assert parse_files_per_call(raw) == value


@pytest.mark.parametrize("raw", ["", " ", "0", "00", "-1", "+1", "4", "10", "1.0", "1e0", "1_0", "one", "٣"])
def test_anything_else_is_not_a_count(raw):
    assert parse_files_per_call(raw) is None


def test_a_very_long_digit_string_is_not_a_count_and_never_reaches_int():
    """int() refuses more than 4300 digits with an error of its own."""
    assert parse_files_per_call("9" * 5000) is None
    assert parse_files_per_call("0" * 5000 + "1") == 1


def test_the_default_is_the_maximum_so_the_count_never_grows():
    assert DEFAULT_FILES_PER_CALL == FILES_PER_CALL_MAX == 3
    assert range_text() == "a whole number from 1 to 3"


@pytest.mark.parametrize(("value", "cap"), [(None, None), (3, None), (2, 2), (1, 1)])
def test_unset_and_the_default_leave_the_batching_alone(value, cap):
    assert call_file_cap(value) == cap


@pytest.mark.parametrize(("provider_type", "takes"), [("api", True), ("cli", False), (None, False), ("", False)])
def test_only_api_providers_take_a_count(provider_type, takes):
    assert takes_files_per_call(provider_type) is takes


@pytest.mark.parametrize(("value", "valid"), [(1, True), (3, True), (0, False), (4, False), (True, False), (1.0, False), ("1", False)])
def test_only_ints_in_range_are_counts(value, valid):
    assert is_files_per_call(value) is valid
