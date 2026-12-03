"""Wire shapes of the dashboard trend: the rows the history chart reads.

Declared here, away from the service that fills them, so the accumulation
logic depends on a contract rather than on the response format.
"""
from __future__ import annotations

from typing import NotRequired, TypedDict


class CoveragePayload(TypedDict):
    """An incomplete run's file analyses on the wire (core/run/coverage.py)."""
    filesTotal: int
    filesRead: int
    filesFailed: int
    filesNotReached: int
    filesExcluded: int


class RunSettingsPayload(TypedDict):
    """What a run was made with, on the wire (core/run/settings_summary.py)."""
    provider: str | None
    models: list[str]
    effort: str | None
    efforts: NotRequired[list[str]]
    effortAsked: NotRequired[str | None]
    thinking: NotRequired[bool]
    temperature: NotRequired[float]
    temperatureDefault: NotRequired[bool]
    temperatures: NotRequired[list[float]]


class RunInfoPayload(TypedDict):
    """A run's identity on the wire: id plus its ISO and display dates.

    Every response that names a run (``availableRuns``, ``selectedRun``,
    ``trend``, ``partialRuns``) carries these three keys, in this order. An
    incomplete run adds ``incompleteReason`` and ``coverage``
    (core/run/completeness.completeness_wire); no other run carries them.
    A run that recorded what it was made with adds ``settings``
    (core/run/settings_summary.settings_wire).
    """
    runId: str
    dateISO: str | None
    dateLabel: str
    incompleteReason: NotRequired[str]
    coverage: NotRequired[CoveragePayload]
    settings: NotRequired[RunSettingsPayload]


class DimensionDetail(TypedDict):
    """One dimension's score/grade/delta within a single run's trend entry.

    Wire shape of ``trend[].dimensionDetails``; the keys are the contract
    the UI reads.
    """
    dimension: str
    score: float | None
    grade: str | None
    delta: float | None
    provisional: NotRequired[bool]  # present, and True, only for a failure-streak score
    violations: int
    majors: int
    openTypes: int
    critical: int


class TrendEntry(TypedDict):
    """One run's accumulated-trend row, in the shape the dashboard HTTP
    response and the UI's history chart consume.

    Wire shape of ``trend``; the keys are the contract the UI reads.
    """
    runId: str
    dateISO: str | None
    dateLabel: str
    status: str
    dimensionsCount: int
    dimensions: list[str]
    dimensionDetails: list[DimensionDetail]
    accumulatedDimensionsCount: int
    runNumericAverage: float | None
    runOverallGrade: str | None
    numericAverage: float | None
    overallGrade: str | None
    violations: int
    majors: int
    openTypes: int
    critical: int
