"""``quodeq evaluate``'s exit code for a finished run."""
from __future__ import annotations

from quodeq.core.run.exit_code import RunExitCode, run_exit_code


def test_a_complete_run_exits_zero():
    assert run_exit_code(0, None, {"security": {"state": "done"}}) == 0


def test_a_run_cut_by_the_time_limit_still_exits_zero():
    dims = {"security": {"state": "done", "exit_reason": "time_limit"}}
    assert run_exit_code(0, "time_limit", dims) == 0


def test_a_run_stopped_by_failures_exits_four():
    assert run_exit_code(0, "failure_streak", {}) == RunExitCode.STOPPED_BY_FAILURES == 4


def test_a_dimension_stopped_by_failures_counts_even_when_the_run_reads_time_limit():
    dims = {"security": {"state": "done", "exit_reason": "failure_streak"}}
    assert run_exit_code(0, "deadline", dims) == 4


def test_a_dimension_the_breaker_stopped_before_any_success_counts():
    dims = {"security": {"state": "incomplete", "reason": "circuit_breaker"},
            "usability": {"state": "incomplete", "reason": "not_reached"}}
    assert run_exit_code(0, "incomplete_dimensions", dims) == 4


def test_a_failed_pipeline_keeps_its_own_code():
    assert run_exit_code(1, "failure_streak", {}) == 1


def test_three_is_left_to_quodeq_status():
    assert 3 not in {code.value for code in RunExitCode}
