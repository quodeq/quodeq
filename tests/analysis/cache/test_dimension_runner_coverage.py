"""The cached runner counts the files a dimension failed on, out of the files it was given.

Coverage needs three numbers, not two: a file the model failed on and a
file the pool never reached are both unread, for different reasons.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

from quodeq.analysis.cache.dimension_runner import CacheRunOptions, process_dimension_with_cache
from quodeq.core.evidence.model import evidence_coverage
from quodeq.core.run.coverage import Coverage
from tests.analysis.cache.conftest import _make_callbacks, _make_ctx, _setup
from tests.analysis.cache.test_dimension_runner_circuit_breaker import _finding_line


def _marker(file: str, status: str) -> str:
    return json.dumps({"_marker": "file_done", "file": file, "status": status})


class _OneReadOneFailed:
    """Reads a.py, fails on b.py, never reaches c.py, then reports the time limit."""

    def __call__(self, config, dim_id, idx, ctx, callbacks, **_):
        jsonl = (config.work_dir or config.src) / f"{dim_id}_evidence.jsonl"
        jsonl.parent.mkdir(parents=True, exist_ok=True)
        with jsonl.open("a") as out:
            out.write(_finding_line("a.py") + "\n")
            out.write(_marker("a.py", "ok") + "\n")
            out.write(_marker("b.py", "error") + "\n")
        return SimpleNamespace(exit_reason="time_limit")


def test_the_dimension_records_read_failed_and_not_reached(tmp_path, cache):
    config, _src = _setup(tmp_path, {"a.py": "x", "b.py": "y", "c.py": "z"})
    ev = process_dimension_with_cache(
        config, "flexibility", 1, _make_ctx(),
        opts=CacheRunOptions(callbacks=_make_callbacks(), cache=cache, dispatcher=_OneReadOneFailed()),
    )
    assert ev is not None
    assert evidence_coverage(ev) == Coverage(files_total=3, files_read=1, files_failed=1)
