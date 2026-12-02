"""settings.json on disk: written at run start, call settings added, read back in the report."""
from __future__ import annotations

import json

from quodeq.core.evidence.model import Evidence
from quodeq.data.fs.dimension_report.report_io import write_dimension_report
from quodeq.data.fs.run_settings_store import (
    read_run_settings, record_api_settings, write_run_settings,
)


def test_run_settings_round_trip(tmp_path):
    write_run_settings(tmp_path, {"provider": "ollama", "time_limit_s": 600}, {"time_limit_s": "default"})
    record_api_settings(tmp_path, "security", {"max_tokens": 8192})
    record = read_run_settings(tmp_path)
    assert record["run"]["provider"] == "ollama"
    assert record["sources"] == {"time_limit_s": "default"}
    assert record["api"] == {"max_tokens": 8192}


def test_read_run_settings_is_none_when_missing_or_corrupt(tmp_path):
    assert read_run_settings(tmp_path) is None
    (tmp_path / "settings.json").write_text("{not json", encoding="utf-8")
    assert read_run_settings(tmp_path) is None


def test_dimension_report_carries_the_run_settings(tmp_path):
    write_run_settings(tmp_path, {"provider": "ollama"}, {})
    evaluation = tmp_path / "evaluation"
    evidence = Evidence(repository="demo", language="security", date="2026-12-02", source_file_count=1, files_read=1, coverage_pct=100.0)
    write_dimension_report(evidence, {}, "security", evaluation)
    report = json.loads((evaluation / "security.json").read_text(encoding="utf-8"))
    assert report["runSettings"]["run"] == {"provider": "ollama"}


def test_dimension_report_without_a_record_has_no_settings_key(tmp_path):
    evaluation = tmp_path / "evaluation"
    write_dimension_report(Evidence(repository="demo", language="security", date="2026-12-02", source_file_count=1, files_read=1, coverage_pct=100.0), {}, "security", evaluation)
    report = json.loads((evaluation / "security.json").read_text(encoding="utf-8"))
    assert "runSettings" not in report
