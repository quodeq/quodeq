"""Per-call accounting of the findings in a model answer, and its per-file total."""
from __future__ import annotations

from quodeq.core.run.call_drops import call_drops, single_file_drops
from quodeq.core.run.file_outcomes import DimensionFiles, build_file_outcomes

_PARSE = {"parsed": 6, "valid": 4, "repaired": 1, "dropped": 3, "reasons": {"snippet:missing": 1, "line:int_parsing": 1}}


def test_routing_duplicates_join_the_parse_drops():
    findings = [{"file": "a.py"}, {"file": "a.py"}, {"file": "a.py"}, {"file": "elsewhere.py"}]
    drops = call_drops(_PARSE, written=3, files=["a.py"], findings=findings)
    assert drops == {"parsed": 6, "valid": 4, "repaired": 1, "kept": 3, "dropped": 4,
                     "reasons": {"snippet:missing": 1, "line:int_parsing": 1, "duplicate": 1},
                     "outside_call": 1}


def test_an_answer_that_was_not_written_has_no_kept_count():
    drops = call_drops(_PARSE, written=None, files=["a.py"], findings=[])
    assert drops["kept"] is None and drops["dropped"] == 3 and "duplicate" not in drops["reasons"]


def test_a_call_without_an_answer_has_no_accounting():
    assert call_drops(None, written=None, files=["a.py"], findings=[]) is None


def test_only_single_file_calls_attribute_drops_to_a_file():
    calls = [
        {"files": ["a.py", "b.py"], "drops": {"dropped": 5, "reasons": {"x": 5}}},
        {"files": ["a.py"], "drops": {"dropped": 2, "reasons": {"x": 1, "y": 1}}},
        {"files": ["a.py"], "drops": {"dropped": 1, "reasons": {"y": 1}}},
    ]
    assert single_file_drops(calls) == (3, {"x": 1, "y": 2})
    assert single_file_drops(calls[:1]) == (None, None)
    assert single_file_drops([{"files": ["a.py"], "drops": None}]) == (None, None)


def test_the_file_record_carries_the_unambiguous_total():
    dim = DimensionFiles(dimension="security", files=["a.py", "b.py"], misses=["a.py", "b.py"],
                         last_status={"a.py": "ok", "b.py": "ok"})
    calls = [
        {"files": ["a.py", "b.py"], "status": "deferred", "drops": {"dropped": 4, "reasons": {"x": 4}}},
        {"files": ["a.py"], "status": "ok", "drops": {"dropped": 1, "reasons": {"duplicate": 1}}},
        {"files": ["b.py"], "status": "ok", "drops": {"dropped": 0, "reasons": {}}},
    ]
    a, b = build_file_outcomes(dim, calls)
    assert (a.findings_dropped, a.drop_reasons) == (1, {"duplicate": 1})
    assert (b.findings_dropped, b.drop_reasons) == (0, {})


def test_the_counts_add_up_with_repairs_and_duplicates():
    drops = call_drops(_PARSE, written=3, files=["a.py"], findings=[])
    assert drops["parsed"] + drops["repaired"] == drops["kept"] + drops["dropped"]


def test_a_bare_name_of_a_carried_path_is_inside_the_call():
    findings = [{"file": "main.py"}, {"file": "src/main.py"}, {"file": "lib/main.py"}, {"file": "other.py"}, {}]
    drops = call_drops(_PARSE, written=None, files=["src/main.py"], findings=findings)
    assert drops["outside_call"] == 3  # lib/main.py names another path; other.py and no file are outside
