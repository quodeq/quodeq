"""status.json carries the run's coverage, summed over its dimensions."""
from __future__ import annotations

from pathlib import Path

from quodeq.analysis.run_lifecycle import RunLifecycleContext
from quodeq.core.run.coverage import Coverage
from quodeq.core.run.dimensions import DimState
from quodeq.data.fs.dimensions_state_store import read_dimensions, write_dim_state
from quodeq.data.fs.run_status_store import read_status


def _finish(run_dir: Path, dim: str, coverage: Coverage, exit_reason: str | None = None) -> None:
    write_dim_state(run_dir, dim, DimState.RUNNING)
    write_dim_state(run_dir, dim, DimState.DONE, exit_reason=exit_reason, coverage=coverage)


def test_a_finished_dimension_records_its_coverage(tmp_path: Path) -> None:
    _finish(tmp_path, "security", Coverage(50, 15, 5), "time_limit")
    record = read_dimensions(tmp_path)["dimensions"]["security"]
    assert record["coverage"] == {"files_total": 50, "files_read": 15, "files_failed": 5, "files_not_reached": 30,
                                  "files_excluded": 0}


def test_the_run_status_sums_its_dimensions(tmp_path: Path) -> None:
    with RunLifecycleContext(run_dir=tmp_path, job_id="j1", dimensions=["security", "usability"]) as lifecycle:
        _finish(tmp_path, "security", Coverage(50, 50))
        _finish(tmp_path, "usability", Coverage(50, 15), "time_limit")
        lifecycle.transition_to_finalizing()

    status = read_status(tmp_path)
    assert status["coverage"] == {"files_total": 100, "files_read": 65, "files_failed": 0, "files_not_reached": 35,
                                  "files_excluded": 0}


def test_a_dimension_never_reached_counts_as_files_not_reached(tmp_path: Path) -> None:
    with RunLifecycleContext(run_dir=tmp_path, job_id="j1", dimensions=["security", "usability"]) as lifecycle:
        _finish(tmp_path, "security", Coverage(50, 50))
        lifecycle.transition_to_finalizing()

    assert read_status(tmp_path)["coverage"]["files_not_reached"] == 50


def test_a_failed_run_still_records_what_it_covered(tmp_path: Path) -> None:
    try:
        with RunLifecycleContext(run_dir=tmp_path, job_id="j1", dimensions=["security"]):
            _finish(tmp_path, "security", Coverage(50, 20))
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    status = read_status(tmp_path)
    assert (status["state"], status["coverage"]["files_read"]) == ("failed", 20)


def test_the_run_status_sums_excluded_files(tmp_path: Path) -> None:
    with RunLifecycleContext(run_dir=tmp_path, job_id="j1", dimensions=["security", "usability"]) as lifecycle:
        _finish(tmp_path, "security", Coverage(48, 48, 0, 2))
        _finish(tmp_path, "usability", Coverage(48, 48, 0, 2))
        lifecycle.transition_to_finalizing()

    coverage = read_status(tmp_path)["coverage"]
    assert (coverage["files_excluded"], coverage["files_not_reached"]) == (4, 0)
