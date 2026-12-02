"""Per-file records: one outcome per file, call details folded in."""
from __future__ import annotations

from quodeq.core.run.coverage import Coverage
from quodeq.core.run.file_outcomes import DimensionFiles, build_file_outcomes, outcome_coverage


def _dim(**overrides) -> DimensionFiles:
    values = {
        "dimension": "security", "files": ["a.py", "b.py", "c.py", "d.py"],
        "misses": ["b.py", "c.py", "d.py"], "last_status": {"b.py": "ok", "c.py": "error"},
        "excluded": ["big.py"],
    }
    values.update(overrides)
    return DimensionFiles(**values)


def _by_path(records):
    return {r.path: r for r in records}


def test_each_file_gets_the_outcome_coverage_counts_it_under():
    records = _by_path(build_file_outcomes(_dim()))
    assert {p: r.outcome for p, r in records.items()} == {
        "a.py": "read", "b.py": "read", "c.py": "failed", "d.py": "not_reached", "big.py": "excluded"}
    assert (records["a.py"].cached, records["b.py"].cached) == (True, False)


def test_a_file_that_failed_then_succeeded_is_read():
    records = _by_path(build_file_outcomes(_dim(last_status={"c.py": "ok"})))
    assert records["c.py"].outcome == "read"


def test_records_add_up_to_the_coverage():
    assert outcome_coverage(build_file_outcomes(_dim())) == Coverage(
        files_total=4, files_read=2, files_failed=1, files_excluded=1)


def test_a_cut_answer_sent_again_counts_two_attempts():
    calls = [
        {"files": ["b.py", "c.py"], "status": "deferred", "truncated": True, "finish_reason": "length",
         "duration_s": 40.0, "usage": {"completion_tokens": 8192}, "reasoning_effort": "none"},
        {"files": ["b.py"], "status": "ok", "truncated": False, "finish_reason": "stop",
         "duration_s": 12.5, "usage": {"completion_tokens": 900, "prompt_tokens": 3000}, "reasoning_effort": "none"},
    ]
    b = _by_path(build_file_outcomes(_dim(), calls))["b.py"]
    assert (b.attempts, b.truncated, b.retried, b.finish_reason, b.batch_files) == (2, True, True, "stop", 1)
    assert (b.duration_s, b.tokens) == (52.5, {"completion_tokens": 9092, "prompt_tokens": 3000})


def test_a_file_without_calls_has_no_call_fields():
    d = _by_path(build_file_outcomes(_dim()))["d.py"]
    assert (d.attempts, d.truncated, d.retried, d.tokens, d.duration_s) == (None, False, False, None, None)
