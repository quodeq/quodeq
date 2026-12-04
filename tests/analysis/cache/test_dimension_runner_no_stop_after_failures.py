"""With ``stop_after_failures`` off (``--research``) files failing in a row never stop a run
that has analysed a file; a run in which nothing succeeded still stops (a dead model server)."""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from quodeq.analysis.cache.dimension_runner import CacheRunOptions, process_dimension_with_cache
from quodeq.analysis.cache.failure_breaker import NO_SUCCESS_STOP_SECTION
from quodeq.analysis.cache.failure_streak import CircuitBreakerError
from quodeq.data.fs.run_settings_store import read_run_settings
from quodeq.shared import cancellation
from tests.analysis.cache.conftest import _make_callbacks, _make_ctx, _make_dummy_evidence, _setup

_THRESHOLD = 3


@pytest.fixture(autouse=True)
def _fresh_cancellation():
    cancellation.reset()
    yield
    cancellation.reset()


def _marker(file: str, status: str) -> str:
    return json.dumps({"_marker": "file_done", "file": file, "status": status}) + "\n"


def _run(tmp_path: Path, cache, statuses: list[str], *, earlier_dimension_ok: bool = False):
    """One research dimension whose files end with *statuses*; returns (evidence, run dir)."""
    config, _src = _setup(tmp_path, {"a.py": "x"})
    options = replace(config.options, failure_streak_threshold=_THRESHOLD, stop_after_failures=False)
    config = replace(config, options=options, run_dir=tmp_path / "run")
    config.run_dir.mkdir()
    evidence_dir = config.work_dir or config.src
    evidence_dir.mkdir(parents=True, exist_ok=True)
    if earlier_dimension_ok:
        (evidence_dir / "reliability_evidence.jsonl").write_text(_marker("r.py", "ok"))

    def dispatcher(config, dim_id, idx, ctx, callbacks, **_):
        with (evidence_dir / f"{dim_id}_evidence.jsonl").open("a") as out:
            out.writelines(_marker(f"f{i}.py", status) for i, status in enumerate(statuses))
        return _make_dummy_evidence(files_read=len(statuses))

    evidence = process_dimension_with_cache(
        config, "security", idx=1, ctx=_make_ctx(),
        opts=CacheRunOptions(callbacks=_make_callbacks(), cache=cache, dispatcher=dispatcher),
    )
    return evidence, config.run_dir


def test_one_success_then_a_long_failure_streak_does_not_stop(tmp_path: Path, cache):
    evidence, run_dir = _run(tmp_path, cache, ["ok"] + ["error"] * 10)
    assert evidence is not None and evidence.exit_reason != "failure_streak"
    assert not cancellation.is_cancelled()
    assert NO_SUCCESS_STOP_SECTION not in (read_run_settings(run_dir) or {})


def test_a_success_in_an_earlier_dimension_counts(tmp_path: Path, cache):
    _run(tmp_path, cache, ["error"] * 10, earlier_dimension_ok=True)
    assert not cancellation.is_cancelled()


def test_fewer_failures_than_the_threshold_do_not_stop(tmp_path: Path, cache):
    _run(tmp_path, cache, ["error"] * (_THRESHOLD - 1))
    assert not cancellation.is_cancelled()


def test_a_server_failing_every_call_from_the_start_stops_the_run(tmp_path: Path, cache):
    with pytest.raises(CircuitBreakerError):
        _run(tmp_path, cache, ["error"] * _THRESHOLD)
    assert cancellation.is_cancelled()
    record = read_run_settings(tmp_path / "run")[NO_SUCCESS_STOP_SECTION]
    assert (record["reason"], record["dimension"], record["streak"]) == ("no_file_analysed", "security", _THRESHOLD)
