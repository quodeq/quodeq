"""The dimension report splits the unread files into failed and not reached."""
from __future__ import annotations

from quodeq.data.fs.dimension_report.report_assembly import ReportData, assemble_report_dict


def _report(evidence: dict) -> dict:
    return assemble_report_dict(ReportData(
        dimension="security", evidence=evidence, top_score=None, top_grade=None,
        principle_rows=[], flat_violations=[], flat_compliance=[], sev_tally={},
    ))


def test_the_report_counts_failed_and_not_reached_files():
    report = _report({"source_file_count": 50, "files_read": 15, "files_failed": 5})
    assert (report["filesRead"], report["filesFailed"], report["filesNotReached"]) == (15, 5, 30)


def test_a_diff_run_measures_against_the_files_it_was_given():
    report = _report({"source_file_count": 500, "files_total": 3, "files_read": 3, "files_failed": 0})
    assert (report["filesFailed"], report["filesNotReached"]) == (0, 0)


def test_evidence_without_a_file_total_claims_no_counts():
    report = _report({"files_read": 0})
    assert "filesFailed" not in report and "filesNotReached" not in report


def test_the_report_counts_excluded_files_apart():
    report = _report({"source_file_count": 48, "files_total": 48, "files_read": 48, "files_excluded": 2})
    assert (report["filesExcluded"], report["filesNotReached"]) == (2, 0)


def test_the_report_parser_passes_excluded_files_through(tmp_path):
    import json
    from quodeq.data.fs.report_parser.json_parser import parse_report_json
    path = tmp_path / "security.json"
    path.write_text(json.dumps({"dimension": "security", "filesRead": 48, "filesExcluded": 2}), encoding="utf-8")
    assert parse_report_json(path)["filesExcluded"] == 2
