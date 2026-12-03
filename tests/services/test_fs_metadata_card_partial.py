"""The project card counts the dimensions an incomplete run scored.

A run that ended with files unread is stored ``done`` plus an
``incomplete_reason``; it still feeds the card's score, and the card marks
that score partial. A project fed only by complete runs counts 0.
"""
from __future__ import annotations

from pathlib import Path

from quodeq.core.run.state import RunState
from quodeq.core.types import DimensionResult
from quodeq.data.fs.report_parser.runs import RunInfo
from quodeq.services.fs_project_helpers import CardSummary, read_card_summary

from tests.services.conftest import stub_row_fetcher


def _dim(name: str) -> DimensionResult:
    return DimensionResult(dimension=name, overall_score="7.0/10", overall_grade="B",
                           files_read=5, source_file_count=10)


def _per_run(monkeypatch, per_run: dict[str, list[DimensionResult]]) -> None:
    stub_row_fetcher(monkeypatch, lambda root, proj, rid: per_run.get(rid, []))


def _run(run_id: str, day: int, reason: str | None = None) -> RunInfo:
    return RunInfo(run_id=run_id, date_iso=f"2026-01-0{day}", date_label=f"Jan 0{day}",
                   status=RunState.DONE, incomplete_reason=reason)


def test_complete_runs_only_count_zero(monkeypatch):
    _per_run(monkeypatch, {"r1": [_dim("security"), _dim("reliability")]})
    card = read_card_summary(Path("/r"), "proj-card-complete", [_run("r1", 1)], cache_enabled=False)
    assert card.partial_dims == 0
    assert card.score == 7.0


def test_dimensions_from_an_incomplete_run_are_counted(monkeypatch):
    # The newest run is incomplete and scored security only; reliability
    # still comes from the older complete run.
    _per_run(monkeypatch, {"new": [_dim("security")], "old": [_dim("security"), _dim("reliability")]})
    runs = [_run("new", 2, reason="time_limit"), _run("old", 1)]
    card = read_card_summary(Path("/r"), "proj-card-partial", runs, cache_enabled=False)
    assert card.partial_dims == 1


def test_a_summary_cached_before_the_count_reads_zero():
    card = CardSummary.of({"grade": "Good", "score": 7.0, "files": 10}, pending=False)
    assert (card.grade, card.partial_dims, card.pending) == ("Good", 0, False)


def test_a_complete_project_sends_no_partial_field():
    """The listing payload of a project fed only by complete runs is what it was."""
    from quodeq.core.types.project import ProjectEntry
    from quodeq.shared.serialization import to_camel_dict

    assert "partialDims" not in to_camel_dict(ProjectEntry(id="p", name="p"))
    assert to_camel_dict(ProjectEntry(id="p", name="p", partial_dims=2))["partialDims"] == 2


def test_the_remote_mapper_reads_a_missing_count_as_none():
    from quodeq.data.mappers import parse_project_entry

    # get_int reads a missing key as 0, which the entry stores as None (no field).
    assert parse_project_entry({"id": "p", "name": "p"}).partial_dims is None
    assert parse_project_entry({"id": "p", "name": "p", "partialDims": 2}).partial_dims == 2
