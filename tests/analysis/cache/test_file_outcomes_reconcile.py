"""The per-file records reconcile with piece 1's coverage, computed by its own functions."""
from __future__ import annotations

import json
from types import SimpleNamespace

from quodeq.analysis.cache.dimension_runner import compute_files_read
from quodeq.analysis.cache.file_outcomes_record import record_file_outcomes
from quodeq.core.evidence.model import Evidence
from quodeq.core.run.coverage import Coverage
from quodeq.core.run.file_outcomes import DimensionFiles, build_file_outcomes, outcome_coverage
from quodeq.data.fs.evidence_markers import latest_file_status, tally_evidence_markers
from quodeq.data.fs.file_records_store import append_call

_FILES = ["hit.py", "ok.py", "err.py", "retry_ok.py", "later.py", "never.py"]
_MISSES = ["ok.py", "err.py", "retry_ok.py", "later.py", "never.py"]
_EXCLUDED = ("huge.py",)


def _read_records(run_dir, dimension):
    path = run_dir / "file_records" / f"{dimension}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def _marker(file: str, status: str) -> str:
    return json.dumps({"_marker": "file_done", "file": file, "status": status})


def _jsonl(tmp_path):
    path = tmp_path / "evidence" / "security_evidence.jsonl"
    path.parent.mkdir(parents=True)
    lines = [
        json.dumps({"file": "ok.py", "principle": "p", "type": "violation"}),
        _marker("ok.py", "ok"), _marker("err.py", "error"),
        _marker("retry_ok.py", "error"), _marker("retry_ok.py", "ok"),
        _marker("later.py", "error"),
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _piece1_coverage(jsonl) -> Coverage:
    """The dimension's coverage the way dimension_runner._parse_dim_jsonl computes it."""
    classify = SimpleNamespace(misses=_MISSES)
    _ok, failed = tally_evidence_markers(jsonl)
    return Coverage(files_total=len(_FILES), files_read=compute_files_read(classify, jsonl, _FILES),
                    files_failed=failed, files_excluded=len(_EXCLUDED))


def test_per_file_outcomes_sum_to_the_coverage_totals(tmp_path):
    jsonl = _jsonl(tmp_path)
    dim = DimensionFiles("security", _FILES, _MISSES, latest_file_status(jsonl), _EXCLUDED)
    records = build_file_outcomes(dim)
    expected = _piece1_coverage(jsonl)
    assert outcome_coverage(records) == expected
    assert (expected.files_read, expected.files_failed, expected.files_not_reached) == (3, 2, 1)


def _evidence(coverage: Coverage) -> Evidence:
    return Evidence(repository="demo", language="security", date="2026-12-02",
                    source_file_count=coverage.files_total, files_read=coverage.files_read, coverage_pct=0.0,
                    files_failed=coverage.files_failed, files_total=coverage.files_total,
                    files_excluded=coverage.files_excluded)


def test_record_file_outcomes_writes_records_that_reconcile(tmp_path):
    jsonl = _jsonl(tmp_path)
    run_dir = tmp_path / "run"
    append_call(run_dir, "security", {"files": ["ok.py", "err.py"], "status": "ok", "duration_s": 3.0})
    cctx = SimpleNamespace(dimension="security", files=_FILES, classify=SimpleNamespace(misses=_MISSES),
                           jsonl=jsonl, excluded_files=_EXCLUDED)
    warnings: list[str] = []
    log = SimpleNamespace(warning=warnings.append)
    record_file_outcomes(SimpleNamespace(run_dir=run_dir), cctx, _evidence(_piece1_coverage(jsonl)), log=log)
    rows = _read_records(run_dir, "security")
    counts = {o: sum(1 for r in rows if r["outcome"] == o) for o in ("read", "failed", "not_reached", "excluded")}
    assert counts == {"read": 3, "failed": 2, "not_reached": 1, "excluded": 1}
    assert next(r for r in rows if r["path"] == "ok.py")["attempts"] == 1
    assert warnings == []


def test_a_mismatch_with_the_coverage_is_logged(tmp_path):
    jsonl = _jsonl(tmp_path)
    cctx = SimpleNamespace(dimension="security", files=_FILES, classify=SimpleNamespace(misses=_MISSES),
                           jsonl=jsonl, excluded_files=_EXCLUDED)
    wrong = Coverage(files_total=len(_FILES), files_read=6, files_failed=0, files_excluded=1)
    log = SimpleNamespace(warning=lambda message: warnings.append(message))
    warnings: list[str] = []
    record_file_outcomes(SimpleNamespace(run_dir=tmp_path / "run"), cctx, _evidence(wrong), log=log)
    assert "do not add up" in warnings[0]
