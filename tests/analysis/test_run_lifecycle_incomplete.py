"""A run that ends cleanly with files unread stays ``done`` and records why it is incomplete."""
from __future__ import annotations

from pathlib import Path

from quodeq.analysis.run_lifecycle import RunLifecycleContext
from quodeq.core.run.coverage import Coverage
from quodeq.core.run.dimensions import DimState
from quodeq.data.fs.dimensions_state_store import write_dim_state
from quodeq.data.fs.run_status_store import read_status


def _finish(run_dir: Path, dim: str, coverage: Coverage, exit_reason: str | None = None) -> None:
    write_dim_state(run_dir, dim, DimState.RUNNING)
    write_dim_state(run_dir, dim, DimState.DONE, exit_reason=exit_reason, coverage=coverage)


def _run(run_dir: Path, *finished: tuple[str, Coverage, str | None], dims: list[str] | None = None) -> dict:
    names = dims or [name for name, _, _ in finished]
    with RunLifecycleContext(run_dir=run_dir, job_id="j1", dimensions=names) as lifecycle:
        for name, coverage, reason in finished:
            _finish(run_dir, name, coverage, reason)
        lifecycle.transition_to_finalizing()
    return read_status(run_dir)


def test_a_complete_run_is_done_with_no_reason(tmp_path: Path) -> None:
    status = _run(tmp_path, ("security", Coverage(50, 50), None))
    assert (status["state"], "incomplete_reason" in status) == ("done", False)


def test_a_run_cut_by_its_time_limit_records_why(tmp_path: Path) -> None:
    status = _run(tmp_path, ("security", Coverage(50, 29), "time_limit"))
    assert (status["state"], status["incomplete_reason"], status["exit_reason"]) == (
        "done", "time_limit", "time_limit")


def test_a_run_with_failed_files_records_why(tmp_path: Path) -> None:
    status = _run(tmp_path, ("security", Coverage(50, 49, 1), None))
    assert (status["state"], status["incomplete_reason"], status["coverage"]["files_failed"]) == (
        "done", "failures", 1)


def test_a_run_whose_dimensions_were_not_reached_records_why(tmp_path: Path) -> None:
    status = _run(tmp_path, ("security", Coverage(50, 50), None), dims=["security", "usability"])
    assert (status["state"], status["incomplete_reason"]) == ("done", "stopped")


def _broken_pipe_run(run_dir: Path, finished: list[tuple[str, Coverage]], dims: list[str]) -> dict:
    try:
        with RunLifecycleContext(run_dir=run_dir, job_id="j1", dimensions=dims):
            for name, coverage in finished:
                _finish(run_dir, name, coverage)
            raise BrokenPipeError
    except BrokenPipeError:
        pass
    return read_status(run_dir)


def test_a_broken_pipe_after_every_file_was_read_is_complete(tmp_path: Path) -> None:
    status = _broken_pipe_run(tmp_path, [("security", Coverage(50, 50))], ["security"])
    assert (status["state"], "incomplete_reason" in status) == ("done", False)


def test_a_broken_pipe_before_a_dimension_finished_records_a_stop(tmp_path: Path) -> None:
    status = _broken_pipe_run(tmp_path, [("security", Coverage(50, 50))], ["security", "usability"])
    assert (status["state"], status["incomplete_reason"]) == ("done", "stopped")


def test_a_broken_pipe_before_any_dimension_finished_records_a_stop(tmp_path: Path) -> None:
    status = _broken_pipe_run(tmp_path, [], ["security"])
    assert (status["state"], status.get("incomplete_reason")) == ("done", "stopped")
