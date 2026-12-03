"""A finished run is complete only when it read every file it set out to read."""
from __future__ import annotations

import pytest

from quodeq.core.run.completeness import IncompleteReason, incomplete_reason
from quodeq.core.run.coverage import Coverage


def test_a_run_that_read_every_file_has_no_reason() -> None:
    assert incomplete_reason(Coverage(50, 50), None) is None


def test_excluded_files_do_not_make_a_run_incomplete() -> None:
    assert incomplete_reason(Coverage(48, 48, 0, 2), None) is None


def test_a_run_without_coverage_or_a_stop_is_not_judged() -> None:
    assert incomplete_reason(None, None) is None


@pytest.mark.parametrize(("exit_reason", "expected"), [
    ("time_limit", IncompleteReason.TIME_LIMIT),
    ("incomplete_dimensions", IncompleteReason.STOPPED),
])
def test_a_run_without_coverage_is_judged_by_its_stop(exit_reason, expected) -> None:
    assert incomplete_reason(None, exit_reason) is expected


def test_a_run_with_no_files_to_read_is_complete() -> None:
    assert incomplete_reason(Coverage(0, 0), None) is None


@pytest.mark.parametrize(("coverage", "exit_reason", "expected"), [
    (Coverage(50, 29), "time_limit", IncompleteReason.TIME_LIMIT),
    (Coverage(50, 29), "deadline", IncompleteReason.TIME_LIMIT),
    (Coverage(50, 29, 3), "time_limit", IncompleteReason.TIME_LIMIT),
    (Coverage(50, 20, 5), "failure_streak", IncompleteReason.STOPPED),
    (Coverage(100, 50), "incomplete_dimensions", IncompleteReason.STOPPED),
    (Coverage(50, 40), None, IncompleteReason.FAILURES),
    (Coverage(50, 49, 1), None, IncompleteReason.FAILURES),
])
def test_the_reason_names_what_left_files_unread(coverage, exit_reason, expected) -> None:
    assert incomplete_reason(coverage, exit_reason) is expected

