"""With ``stop_after_failures`` off (``--research``) only a model server that does not answer
stops a run, and only while nothing has been analysed; failed answers never stop it."""
from __future__ import annotations

import json
import time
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
NO_ANSWER, ANSWERED_ERROR, OK = "no_answer", "error", "ok"  # a refused call, a cut or 4xx answer, a success
_TRIP_WAIT_S = 5.0


@pytest.fixture(autouse=True)
def _fresh_cancellation():
    cancellation.reset()
    yield
    cancellation.reset()


def _marker(file: str, kind: str) -> str:
    entry = {"_marker": "file_done", "file": file, "status": "ok" if kind == OK else "error"}
    if kind == NO_ANSWER:
        entry["cause"] = "no_answer"
    return json.dumps(entry) + "\n"


def _write(jsonl: Path, markers: list[tuple[str, str]]) -> None:
    with jsonl.open("a") as out:
        out.writelines(_marker(file, kind) for file, kind in markers)


def _config(tmp_path: Path, files: list[str]):
    config, _src = _setup(tmp_path, {name: "x" for name in files})
    options = replace(config.options, failure_streak_threshold=_THRESHOLD, stop_after_failures=False)
    config = replace(config, options=options, run_dir=tmp_path / "run")
    config.run_dir.mkdir()
    (config.work_dir or config.src).mkdir(parents=True, exist_ok=True)
    return config


def _run(config, cache, dispatcher):
    return process_dimension_with_cache(
        config, "security", idx=1, ctx=_make_ctx(),
        opts=CacheRunOptions(callbacks=_make_callbacks(), cache=cache, dispatcher=dispatcher),
    )


def _writing(kinds: list[str]):
    """A dispatcher that ends one file per kind, in order."""
    def dispatcher(config, dim_id, idx, ctx, callbacks, **_):
        jsonl = (config.work_dir or config.src) / f"{dim_id}_evidence.jsonl"
        _write(jsonl, [(f"f{i}.py", kind) for i, kind in enumerate(kinds)])
        return _make_dummy_evidence(files_read=len(kinds))
    return dispatcher


def _stopped(tmp_path: Path) -> bool:
    return cancellation.is_cancelled() or NO_SUCCESS_STOP_SECTION in (read_run_settings(tmp_path / "run") or {})


def test_a_server_that_never_answers_stops_the_run(tmp_path: Path, cache):
    with pytest.raises(CircuitBreakerError):
        _run(_config(tmp_path, ["a.py"]), cache, _writing([NO_ANSWER] * _THRESHOLD))
    assert cancellation.is_cancelled()
    record = read_run_settings(tmp_path / "run")[NO_SUCCESS_STOP_SECTION]
    assert (record["reason"], record["dimension"], record["streak"]) == (
        "model_server_did_not_answer", "security", _THRESHOLD)


@pytest.mark.parametrize("kinds", [
    [NO_ANSWER] * (_THRESHOLD - 1),
    [ANSWERED_ERROR] * 5,  # five cut answers from the start
    [ANSWERED_ERROR] * 6,  # two 3-file calls refused as too long (HTTP 400)
    [NO_ANSWER, NO_ANSWER, ANSWERED_ERROR, NO_ANSWER, NO_ANSWER],  # an answer ends the streak
    [OK] + [NO_ANSWER] * 10,
])
def test_failed_answers_or_an_earlier_success_never_stop(tmp_path: Path, cache, kinds):
    _run(_config(tmp_path, ["a.py"]), cache, _writing(kinds))
    assert not _stopped(tmp_path)


def test_a_success_in_an_earlier_dimension_counts(tmp_path: Path, cache):
    config = _config(tmp_path, ["a.py"])
    _write((config.work_dir or config.src) / "reliability_evidence.jsonl", [("r.py", OK)])
    _run(config, cache, _writing([NO_ANSWER] * 10))
    assert not _stopped(tmp_path)


def test_a_success_landing_after_the_trip_voids_it_and_the_rest_is_sent(tmp_path: Path, cache):
    """Pool: three calls fail at once and trip the breaker; a call in flight then succeeds."""
    files = ["a.py", "b.py", "c.py", "d.py", "e.py", "f.py"]
    config = _config(tmp_path, files)
    sent: list[set[str]] = []

    def pool(config, dim_id, idx, ctx, callbacks, **_):
        jsonl = (config.work_dir or config.src) / f"{dim_id}_evidence.jsonl"
        sent.append(set(config.options.incremental_file_filter))
        if len(sent) == 1:
            _write(jsonl, [(name, NO_ANSWER) for name in files[:_THRESHOLD]])
            deadline = time.monotonic() + _TRIP_WAIT_S
            while not cancellation.is_cancelled() and time.monotonic() < deadline:
                time.sleep(0.05)
            _write(jsonl, [("d.py", OK)])  # the in-flight call answers after the trip
        else:
            _write(jsonl, [(name, OK) for name in sorted(sent[-1])])
        return _make_dummy_evidence(files_read=1)

    evidence = _run(config, cache, pool)
    assert sent[1] == {"e.py", "f.py"}
    assert evidence is not None and not _stopped(tmp_path)
