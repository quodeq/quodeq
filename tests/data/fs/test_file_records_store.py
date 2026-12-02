"""file_records/ on disk: the call log appends, the per-file records replace."""
from __future__ import annotations

import json

import pytest

from quodeq.data.fs.file_records_store import append_call, read_calls, write_file_outcomes


def _read_records(run_dir, dimension):
    path = run_dir / "file_records" / f"{dimension}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def test_calls_append_in_order(tmp_path):
    append_call(tmp_path, "security", {"files": ["a.py"]})
    append_call(tmp_path, "security", {"files": ["b.py"]})
    assert [c["files"] for c in read_calls(tmp_path, "security")] == [["a.py"], ["b.py"]]


def test_per_file_records_replace_earlier_ones(tmp_path):
    write_file_outcomes(tmp_path, "security", [{"path": "a.py"}, {"path": "b.py"}])
    write_file_outcomes(tmp_path, "security", [{"path": "c.py"}])
    assert _read_records(tmp_path, "security") == [{"path": "c.py"}]


def test_a_missing_call_log_reads_empty(tmp_path):
    assert read_calls(tmp_path, "security") == []


def test_a_dimension_name_cannot_escape_the_directory(tmp_path):
    with pytest.raises(ValueError):
        read_calls(tmp_path, "../x")


def test_an_unserialisable_call_is_logged_not_raised(tmp_path, caplog):
    append_call(tmp_path, "security", {"files": [object()]})
    assert "Could not record" in caplog.text
