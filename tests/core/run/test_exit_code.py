"""``quodeq evaluate``'s exit code for a finished run."""
from __future__ import annotations

from quodeq.core.run.coverage import Coverage
from quodeq.core.run.exit_code import RunExitCode, RunOutcome, is_incomplete, run_exit_code

_DONE = {"security": {"state": "done"}}
_TIME_LIMITED = {"security": {"state": "done", "exit_reason": "time_limit"}}


def _code(reason, dims, coverage=None, *, strict=False, pipeline=0):
    return run_exit_code(pipeline, RunOutcome(reason, dims, coverage), require_complete=strict)


def test_a_complete_run_exits_zero():
    assert _code(None, _DONE, Coverage(50, 50)) == 0


def test_a_run_cut_by_the_time_limit_still_exits_zero():
    assert _code("time_limit", _TIME_LIMITED, Coverage(50, 15)) == 0


def test_a_run_stopped_by_failures_exits_four():
    assert _code("failure_streak", {}) == RunExitCode.STOPPED_BY_FAILURES == 4


def test_a_dimension_stopped_by_failures_counts_even_when_the_run_reads_time_limit():
    assert _code("deadline", {"security": {"state": "done", "exit_reason": "failure_streak"}}) == 4


def test_a_dimension_the_breaker_stopped_before_any_success_counts():
    dims = {"security": {"state": "incomplete", "reason": "circuit_breaker"},
            "usability": {"state": "incomplete", "reason": "not_reached"}}
    assert _code("incomplete_dimensions", dims) == 4


def test_a_failed_pipeline_keeps_its_own_code():
    assert _code("failure_streak", {}, pipeline=1) == 1


def test_three_is_left_to_quodeq_status():
    assert 3 not in {code.value for code in RunExitCode}


def test_require_complete_fails_a_time_limited_run_with_five():
    assert _code("time_limit", _TIME_LIMITED, Coverage(50, 15), strict=True) == RunExitCode.INCOMPLETE == 5


def test_require_complete_passes_a_complete_run():
    assert _code(None, _DONE, Coverage(50, 50), strict=True) == 0


def test_require_complete_keeps_four_for_a_run_stopped_by_failures():
    assert _code("failure_streak", _DONE, Coverage(50, 1, 5), strict=True) == 4


def test_failed_files_alone_make_a_run_incomplete():
    assert is_incomplete(RunOutcome(None, _DONE, Coverage(50, 48, 2)))


def test_a_dimension_that_did_not_finish_makes_a_run_incomplete():
    assert is_incomplete(RunOutcome(None, {"security": {"state": "incomplete", "reason": "not_reached"}}))


def test_excluded_files_alone_do_not_fail_require_complete():
    """Files the provider can never send are shown, not counted as unread (a product call left open)."""
    assert _code(None, _DONE, Coverage(48, 48, 0, 2), strict=True) == 0
