"""A run's coverage in numbers: files to analyse, read, failed and not reached."""
from __future__ import annotations

import pytest

from quodeq.core.run.coverage import Coverage, format_coverage, run_coverage


def test_files_not_reached_are_the_ones_neither_read_nor_failed():
    coverage = Coverage(files_total=50, files_read=15, files_failed=5)
    assert (coverage.files_not_reached, coverage.complete) == (30, False)


def test_a_dimension_that_read_every_file_is_complete():
    assert Coverage(files_total=50, files_read=50).complete


def test_the_wire_shape_round_trips():
    coverage = Coverage(files_total=50, files_read=15, files_failed=5)
    wire = coverage.to_dict()
    assert wire == {"files_total": 50, "files_read": 15, "files_failed": 5, "files_not_reached": 30,
                    "files_excluded": 0}
    assert Coverage.from_dict(wire) == coverage


@pytest.mark.parametrize("raw", [None, "50", {}, {"files_total": 50}, {"files_total": -1, "files_read": 0, "files_failed": 0},
                                 {"files_total": True, "files_read": 0, "files_failed": 0}])
def test_a_malformed_record_reads_as_unknown(raw):
    assert Coverage.from_dict(raw) is None


def test_the_run_sums_its_dimensions():
    total = run_coverage([Coverage(50, 50), Coverage(50, 15, 5)])
    assert total == Coverage(files_total=100, files_read=65, files_failed=5)


def test_a_dimension_without_a_record_counts_every_file_as_not_reached():
    total = run_coverage([Coverage(50, 20), None])
    assert (total.files_total, total.files_read, total.files_not_reached) == (100, 20, 80)


def test_a_run_where_no_dimension_recorded_has_no_coverage():
    assert run_coverage([None, None]) is None


def test_the_summary_names_the_reason_when_files_were_left():
    assert format_coverage(Coverage(50, 15), "time_limit") == "15 of 50 files, time limit"


def test_the_summary_counts_failed_files():
    line = format_coverage(Coverage(50, 1, 5), "failure_streak")
    assert line == "1 of 50 files, 5 failed, stopped after failures in a row"


def test_a_complete_run_reads_all_of_all():
    assert format_coverage(Coverage(50, 50), None) == "50 of 50 files"


def test_excluded_files_sit_outside_the_total_and_leave_it_complete():
    coverage = Coverage(files_total=48, files_read=48, files_excluded=2)
    assert (coverage.complete, coverage.files_not_reached) == (True, 0)


def test_a_record_written_before_excluded_existed_reads_zero():
    old = {"files_total": 50, "files_read": 50, "files_failed": 0, "files_not_reached": 0}
    assert Coverage.from_dict(old).files_excluded == 0


def test_the_run_sums_excluded_files():
    assert run_coverage([Coverage(48, 48, 0, 2), Coverage(48, 40, 0, 2)]).files_excluded == 4


def test_the_summary_names_excluded_files_only_when_there_are_some():
    assert format_coverage(Coverage(48, 48, 0, 2)) == "48 of 48 files, 2 excluded"
    assert format_coverage(Coverage(48, 15, 1, 2), "time_limit") == "15 of 48 files, 1 failed, 2 excluded, time limit"
