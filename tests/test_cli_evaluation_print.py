"""`print_scores` prints suppression-adjusted scores after a scan.

Covers the target behaviour: every line carries the report's majors
(critical + major), open requirement types, density (violations per 100
files read) and coverage when the report exists; the raw count is not on
the line; when a dismissal matches a just-scanned run's evidence, the
evidence-based rescore replaces the grade and a `(N dismissed findings
excluded)` suffix is appended; a dimension without a report prints the
plain `  {dim}: {score}` line.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from quodeq.cli_evaluation import print_scores
from quodeq._cli_scoring import _format_score_line
from quodeq.analysis._report_io import write_dimension_report
from quodeq.core.evidence.parser import EvidenceContext, parse_jsonl_to_evidence
from quodeq.core.scoring.engine import score_evidence
from quodeq.core.scoring.params import DEFAULT_PARAMS
from quodeq.services.dismissed import dismiss_finding, dismissed_keys
from quodeq.services.evidence_rescore import EvidenceScoreRequest, score_dimension_from_evidence

DIM = "maintainability"
# Small source_file_count/files_read (matching tests/services/test_evidence_rescore.py
# and tests/services/test_dashboard_dismiss_consistency.py) keeps this fixture's
# evidence count above the confidence-classification floor in
# core/evidence/model.py:classify_confidence_level -- at a large scale the
# principles read as "low" confidence and deductions are unconditionally
# zeroed, which would make a dismiss-changes-the-score assertion pass
# vacuously regardless of whether the exclusion actually took effect.
SFC, FILES_READ = 10, 5


def _ev_line(req, file, line, sev="major", t="violation", p="Modularity", vt="VT-COUPLING"):
    """One evidence-jsonl judgment (same shape as tests/services/test_evidence_rescore.py)."""
    return {"schema_version": 1, "req": req, "t": t, "file": file, "line": line,
            "severity": sev, "w": "title", "reason": f"reason {req} {file} {line}",
            "vt": vt, "p": p, "d": DIM}


def _build_run(run_dir: Path, dim: str, lines: list[dict]) -> str:
    """Write real evidence + a real scored report for *dim* via the actual
    scoring pipeline (score_evidence + write_dimension_report), so the
    written report's score matches evidence-based rescoring by construction.
    Returns the score string exactly as `run_full` would have produced it.
    """
    ev_dir = run_dir / "evidence"
    ev_dir.mkdir(parents=True, exist_ok=True)
    jsonl = ev_dir / f"{dim}_evidence.jsonl"
    jsonl.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
    evidence = parse_jsonl_to_evidence(jsonl, EvidenceContext(
        language=dim, repository="proj", date_str="2026-01-01",
        source_file_count=SFC, files_read=FILES_READ,
    ))
    scores = score_evidence(evidence, mode="numerical", params=DEFAULT_PARAMS)
    write_dimension_report(evidence, scores, dim, run_dir / "evaluation")
    return f"{scores.overall.weighted_score}/10"


def test_dismissal_prints_adjusted_score_with_suffix(tmp_path, capsys):
    project_dir = tmp_path / "proj"
    run_dir = project_dir / "run1"
    lines = [
        _ev_line("R-1", "a.kt", 10, sev="major", vt="VT-COUPLING"),
        _ev_line("R-2", "a.kt", 20, sev="critical", vt="VT-GODCLASS"),
        _ev_line("R-5", "b.kt", 7, sev="major", vt="VT-COUPLING"),
        _ev_line("C-1", "a.kt", 1, t="compliance"),
        _ev_line("C-3", "b.kt", 3, t="compliance"),
    ]
    original_score = _build_run(run_dir, DIM, lines)

    dismiss_finding(project_dir, {"req": "R-2", "file": "a.kt", "line": 20})
    dismissed = dismissed_keys(project_dir)
    assert dismissed, "dismiss did not register"

    expected = score_dimension_from_evidence(
        run_dir, DIM, EvidenceScoreRequest(
            dismissed=dismissed, deleted=set(),
            source_file_count=SFC, files_read=FILES_READ, params=DEFAULT_PARAMS,
        ),
    )
    assert expected is not None and expected.overall.weighted_score is not None
    # Sanity: the dismiss must actually move the score, or this test would
    # pass vacuously even if suppression exclusion were broken.
    assert f"{expected.overall.weighted_score}/10" != original_score

    print_scores({DIM: original_score}, run_dir, project_dir, DEFAULT_PARAMS)

    out = capsys.readouterr().out
    assert out == (
        f"  {DIM}: {expected.overall.weighted_score}/10  [5 of 10 files]"
        "  (2 major, 2 open types, 60.0 per 100 files) (1 dismissed findings excluded)\n"
    )


def test_no_suppressions_prints_score_with_volume(tmp_path, capsys):
    project_dir = tmp_path / "proj"
    run_dir = project_dir / "run1"
    lines = [
        _ev_line("R-1", "a.kt", 10),
        _ev_line("C-1", "a.kt", 1, t="compliance"),
    ]
    score = _build_run(run_dir, DIM, lines)

    print_scores({DIM: score}, run_dir, project_dir, DEFAULT_PARAMS)

    out = capsys.readouterr().out
    assert out == f"  {DIM}: {score}  [5 of 10 files]  (1 major, 1 open type, 20.0 per 100 files)\n"


def test_dimension_without_evidence_falls_back_to_original_line(tmp_path, capsys):
    """A dismissal is on record for the project (targeting some other
    dimension's finding), but this run has no evidence at all for
    "security" -- must fall back to the stored score, unchanged.
    """
    project_dir = tmp_path / "proj"
    run_dir = project_dir / "run1"
    run_dir.mkdir(parents=True)

    dismiss_finding(project_dir, {"req": "R-9", "file": "z.kt", "line": 1})
    assert dismissed_keys(project_dir), "dismiss did not register"

    print_scores({"security": "8.0/10"}, run_dir, project_dir, DEFAULT_PARAMS)

    out = capsys.readouterr().out
    assert out == "  security: 8.0/10\n"


def test_rescore_exception_falls_back_to_original_line(tmp_path, capsys, monkeypatch):
    """A ValueError during the suppression-aware rescore must never
    propagate. The rescore is a console embellishment layered on top of
    reports already written to disk -- nothing upstream of
    `execute_pipeline` catches a generic exception (only AnalysisError /
    EvaluationError), so a bug here would otherwise crash an
    otherwise-successful scan's exit path with a raw traceback.

    ValueError is what the real call chain can raise: rescore_dimension_
    from_evidence's only unguarded path is validate_path_segment(dim_id)
    rejecting a path-traversal/separator character (everything else it
    calls is already fail-soft internally).
    """
    project_dir = tmp_path / "proj"
    run_dir = project_dir / "run1"
    lines = [
        _ev_line("R-1", "a.kt", 10, sev="major", vt="VT-COUPLING"),
        _ev_line("R-2", "a.kt", 20, sev="critical", vt="VT-GODCLASS"),
        _ev_line("C-1", "a.kt", 1, t="compliance"),
    ]
    original_score = _build_run(run_dir, DIM, lines)

    # A dismissal that matches this run's evidence, so `print_scores` takes
    # the rescore branch (not the "no suppressions" or "no match" fallback).
    dismiss_finding(project_dir, {"req": "R-2", "file": "a.kt", "line": 20})
    assert dismissed_keys(project_dir), "dismiss did not register"

    def _boom(*args, **kwargs):
        raise ValueError("dim_id contains a path separator")

    monkeypatch.setattr("quodeq.cli_evaluation.rescore_dimension_from_evidence", _boom)

    print_scores({DIM: original_score}, run_dir, project_dir, DEFAULT_PARAMS)

    out = capsys.readouterr().out
    assert out == f"  {DIM}: {original_score}  [5 of 10 files]  (2 major, 2 open types, 40.0 per 100 files)\n"


def test_rescore_out_of_scope_error_propagates(tmp_path, monkeypatch):
    """R-FT-7 — an error outside (ValueError,) (e.g. a programming bug) must
    now propagate instead of being swallowed."""
    project_dir = tmp_path / "proj"
    run_dir = project_dir / "run1"
    lines = [
        _ev_line("R-1", "a.kt", 10, sev="major", vt="VT-COUPLING"),
        _ev_line("R-2", "a.kt", 20, sev="critical", vt="VT-GODCLASS"),
        _ev_line("C-1", "a.kt", 1, t="compliance"),
    ]
    original_score = _build_run(run_dir, DIM, lines)
    dismiss_finding(project_dir, {"req": "R-2", "file": "a.kt", "line": 20})
    assert dismissed_keys(project_dir), "dismiss did not register"

    def _boom(*args, **kwargs):
        raise RuntimeError("scoring engine exploded")

    monkeypatch.setattr("quodeq.cli_evaluation.rescore_dimension_from_evidence", _boom)

    with pytest.raises(RuntimeError, match="scoring engine exploded"):
        print_scores({DIM: original_score}, run_dir, project_dir, DEFAULT_PARAMS)


def test_excluded_count_ignores_quarantined_findings(tmp_path, monkeypatch):
    """A dismissed finding that scan time quarantined (principle not in the
    dimension's standard) never entered the grade, so it must not count as
    an exclusion: the printed suffix would otherwise promise a score change
    the rescore does not deliver.
    """
    from quodeq.services.evidence_rescore import rescore_dimension_from_evidence

    monkeypatch.setenv("QUODEQ_EVALUATORS_DIR", str(tmp_path / "no-evals"))
    run_dir = tmp_path / "run"
    ev_dir = run_dir / "evidence"
    ev_dir.mkdir(parents=True)
    lines = [
        _ev_line("M-MOD-1", "a.kt", 10),
        _ev_line("X-1", "z.kt", 3, sev="critical", p="NotInStandard"),
    ]
    (ev_dir / f"{DIM}_evidence.jsonl").write_text(
        "\n".join(json.dumps(l) for l in lines) + "\n", encoding="utf-8")

    rescored = rescore_dimension_from_evidence(
        run_dir, DIM, EvidenceScoreRequest(
            dismissed={("X-1", "z.kt", 3)}, deleted=set(),
            source_file_count=SFC, files_read=FILES_READ, params=DEFAULT_PARAMS))
    assert rescored.excluded == 0


_TOTALS_FRESH = {"violationCount": 945, "severity": {"critical": 0, "major": 2, "minor": 943},
                 "violationsPer100Files": 32.3}


def test_line_leads_with_majors_types_density():
    line = _format_score_line("maintainability", "9.1/10", _TOTALS_FRESH, open_types=30)
    assert line == "  maintainability: 9.1/10  (2 major, 30 open types, 32.3 per 100 files)"


def test_line_counts_critical_as_major():
    totals = {**_TOTALS_FRESH, "severity": {"critical": 1, "major": 2, "minor": 0}}
    assert "3 major" in _format_score_line("d", "5.0/10", totals, open_types=3)


def test_format_score_line_without_totals_is_plain():
    assert _format_score_line("security", "8.0/10", {}) == "  security: 8.0/10"


def test_format_score_line_omits_density_when_none():
    totals = {"violationCount": 2, "severity": {"major": 1}, "violationsPer100Files": None}
    assert _format_score_line("security", "8.0/10", totals) == "  security: 8.0/10  (1 major)"


def test_format_score_line_appends_suffix():
    totals = {"violationCount": 1, "severity": {}}
    line = _format_score_line("security", "7.9/10", totals, suffix=" (1 dismissed findings excluded)")
    assert line == "  security: 7.9/10  (0 major) (1 dismissed findings excluded)"


def test_format_score_line_tolerates_corrupt_counts():
    totals = {"violationCount": "many", "severity": {"major": None}}
    line = _format_score_line("security", "8.0/10", totals)
    assert line == "  security: 8.0/10  (0 major)"


def test_line_puts_the_files_it_rests_on_next_to_the_grade():
    line = _format_score_line("security", "6.1/10", _TOTALS_FRESH, open_types=3,
                              coverage="15 of 50 files, time limit")
    assert line == "  security: 6.1/10  [15 of 50 files, time limit]  (2 major, 3 open types, 32.3 per 100 files)"


def test_report_coverage_reads_the_counts_and_the_reason():
    from quodeq.cli_run_outcome import report_coverage
    report = {"sourceFileCount": 50, "filesRead": 15, "filesFailed": 5, "filesNotReached": 30,
              "exitReason": "time_limit"}
    assert report_coverage(report) == "15 of 50 files, 5 failed, time limit"
    assert report_coverage({"sourceFileCount": 50, "filesRead": 50}) == "50 of 50 files"
