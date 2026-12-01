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


class _ReadsEverything:
    """Reads every file it was given."""

    def __init__(self) -> None:
        self.files: set[str] = set()

    def __call__(self, config, dim_id, idx, ctx, callbacks, **_):
        self.files = set(config.options.incremental_file_filter or ())
        jsonl = (config.work_dir or config.src) / f"{dim_id}_evidence.jsonl"
        with jsonl.open("a") as out:
            for name in sorted(self.files):
                out.write(_finding_line(name) + "\n")
                out.write(_marker(name, "ok") + "\n")
        return SimpleNamespace(exit_reason=None)


def _run(config, cache, dispatcher):
    return process_dimension_with_cache(
        config, "flexibility", 1, _make_ctx(),
        opts=CacheRunOptions(callbacks=_make_callbacks(), cache=cache, dispatcher=dispatcher),
    )


def test_a_file_over_the_api_size_cap_is_not_counted_as_not_reached(tmp_path, cache, api_provider):
    """The provider can never send it, so it is outside the total: the run reads 2 of 2, not 2 of 3,
    and the file is counted as excluded so the skip is visible."""
    from tests.analysis._api_size_cap_dispatch_helpers import CAP
    config, _src = _setup(tmp_path, {"a.py": "x", "b.py": "y", "big.py": "z" * (CAP + 1)})
    dispatcher = _ReadsEverything()
    ev = _run(config, cache, dispatcher)
    assert dispatcher.files == {"a.py", "b.py"}
    assert evidence_coverage(ev) == Coverage(files_total=2, files_read=2, files_excluded=1)


def test_a_dimension_served_from_the_cache_reads_all_of_all(tmp_path, cache):
    """All hits: no dispatch, no file_done markers, every file counted as read."""
    config, _src = _setup(tmp_path, {"a.py": "x", "b.py": "y"})
    _run(config, cache, _ReadsEverything())
    (tmp_path / "work" / "flexibility_evidence.jsonl").unlink()
    second = _ReadsEverything()
    ev = _run(config, cache, second)
    assert second.files == set()
    assert evidence_coverage(ev) == Coverage(files_total=2, files_read=2)
