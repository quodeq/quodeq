"""A dimension that ran out of time says so after the cache re-parse.

The pool reports ``time_limit`` on the evidence it returns. The cached
runner then rebuilds the evidence from the findings file, which holds no
record of why dispatch stopped. BenchmarkJava-50 on 2026-12-01: nine runs
read 7 to 39 of 50 files and every one of them was recorded as ``done``.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

from quodeq.analysis.cache.dimension_runner import CacheRunOptions, process_dimension_with_cache
from tests.analysis.cache.conftest import _make_callbacks, _make_ctx, _setup
from tests.analysis.cache.test_dimension_runner_circuit_breaker import _finding_line


class _StoppedDispatcher:
    """Analyses one file, then returns evidence carrying *exit_reason*."""

    def __init__(self, exit_reason: str | None) -> None:
        self.exit_reason = exit_reason

    def __call__(self, config, dim_id, idx, ctx, callbacks, **_):
        jsonl = (config.work_dir or config.src) / f"{dim_id}_evidence.jsonl"
        jsonl.parent.mkdir(parents=True, exist_ok=True)
        with jsonl.open("a") as out:
            out.write(_finding_line("a.py") + "\n")
            out.write(json.dumps({"_marker": "file_done", "file": "a.py", "status": "ok"}) + "\n")
        return SimpleNamespace(exit_reason=self.exit_reason)


def _run(tmp_path, cache, exit_reason):
    config, _src = _setup(tmp_path, {"a.py": "x", "b.py": "y"})
    return process_dimension_with_cache(
        config, "flexibility", 1, _make_ctx(),
        opts=CacheRunOptions(
            callbacks=_make_callbacks(), cache=cache, dispatcher=_StoppedDispatcher(exit_reason)),
    )


def test_time_limit_survives_the_reparse(tmp_path, cache):
    ev = _run(tmp_path, cache, "time_limit")
    assert ev is not None and ev.exit_reason == "time_limit"


def test_a_dimension_that_finished_is_not_given_a_reason(tmp_path, cache):
    ev = _run(tmp_path, cache, "done")
    assert ev is not None and ev.exit_reason is None
