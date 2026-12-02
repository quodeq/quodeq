"""Parsers for JSON-format evaluation reports and evidence files."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from quodeq.data.fs.report_parser._totals import build_totals
from quodeq.core.types import Finding
from quodeq.shared import request_metrics
from quodeq.data.fs.report_files import read_report_json
from quodeq.shared.utils import read_json
from quodeq.core.finding_builder import FindingSpec, build_finding_base
from quodeq.core.finding_coercions import coerce_scope_downgrade

_logger = logging.getLogger(__name__)
_CURRENT_SCHEMA_VERSION = 1
_SUPPORTED_SCHEMA_VERSIONS = frozenset({None, _CURRENT_SCHEMA_VERSION})
_EVIDENCE_SUFFIX = "_evidence.json"


def empty_severity_buckets() -> dict[str, list]:
    """Return a fresh ``{critical: [], major: [], minor: []}`` dict."""
    return {"critical": [], "major": [], "minor": []}


def build_finding(item: dict, *, include_severity: bool) -> Finding:
    """Build a normalized finding from a violation or compliance item."""
    return build_finding_base(FindingSpec(
        practice_id=item.get("principle"),
        file=item.get("file"),
        line=item.get("line"),
        end_line=item.get("end_line"),
        title=item.get("title"),
        reason=item.get("reason"),
        snippet=item.get("snippet"),
        severity=item.get("severity"),
        cwe=item.get("cwe"),
        req=item.get("req"),
        req_refs=item.get("req_refs"),
        context=item.get("context"),
        scope=item.get("scope"),
        include_severity=include_severity,
        provenance_downgrade=bool(item.get("provenance_downgrade")),
        # Coerced rather than passed through: the scope gate's restore path
        # reads `from` off this marker and writes it to severity, so a
        # malformed value arriving here must not reach it.
        scope_downgrade=coerce_scope_downgrade(item.get("scope_downgrade")),
        carried_forward=bool(item.get("carried_forward")),
    ))


def _dict_entries(data: dict, key: str) -> list[dict]:
    """Dict entries from ``data[key]``: a non-list value yields none, and a
    list keeps only its dict entries -- callers below (``build_finding``)
    index into each entry, so a non-dict item must never reach them."""
    raw = data.get(key)
    return [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []


def parse_report_json(json_path: Path) -> dict[str, Any] | None:
    """Parse a dimension evaluation JSON file into a normalized report dict."""
    request_metrics.count("report_reads")
    try:
        data = read_report_json(json_path)
    except (OSError, EOFError, ValueError, UnicodeDecodeError) as exc:
        _logger.warning("Failed to parse report %s: %s", json_path.name, exc)
        return None

    sv = data.get("schema_version")
    if sv not in _SUPPORTED_SCHEMA_VERSIONS:
        _logger.warning("Unsupported schema_version %s in %s; attempting best-effort parse", sv, json_path.name)

    violation_items = _dict_entries(data, "violations")
    compliance_items = _dict_entries(data, "compliance")
    dropped = 0
    for key, kept in (("violations", violation_items), ("compliance", compliance_items)):
        raw = data.get(key)
        if isinstance(raw, list):
            dropped += len(raw) - len(kept)
    if dropped:
        _logger.warning("Dropped %d malformed finding entries in %s", dropped, json_path.name)

    violations = [build_finding(v, include_severity=True) for v in violation_items]
    compliance = [build_finding(c, include_severity=False) for c in compliance_items]

    return {
        "dimension": data.get("dimension"),
        "overallScore": data.get("overallScore"),
        "overallGrade": data.get("overallGrade"),
        # filesRead / sourceFileCount: surface evidence coverage so the
        # dashboard can render a "Partial" badge when a run was deadline-
        # truncated. Pre-Phase-1 reports lack filesRead; the UI treats
        # missing values as "no coverage signal" and skips the badge.
        "filesRead": data.get("filesRead"),
        "sourceFileCount": data.get("sourceFileCount"),
        # Of the files not read: those the model failed on and those never
        # reached; and the files the provider can never send (size cap).
        # Absent (None) on reports written before the fields existed.
        "filesFailed": data.get("filesFailed"),
        "filesNotReached": data.get("filesNotReached"),
        "filesExcluded": data.get("filesExcluded"),
        # The settings the run actually ran with (settings.json); absent on
        # reports written before the record existed.
        "runSettings": data.get("runSettings"),
        # Findings that never reached scoring because they named a principle
        # outside the standard. Same trust-signal tier as the coverage numbers;
        # reports written before this field default to 0 (nothing known dropped).
        "quarantinedCount": data.get("quarantinedCount", 0),
        "exitReason": data.get("exitReason"),
        "principles": [
            {"name": p.get("name"), "score": p.get("score"), "grade": p.get("grade")}
            for p in _dict_entries(data, "principles")
        ],
        "detailPrinciples": [],
        "violations": violations,
        "compliance": compliance,
        "totals": build_totals(violations, compliance),
    }


def parse_evidence_file(evidence_path: Path) -> dict[str, Any]:
    """Extract dimension metadata from an evidence JSON file."""
    dimension = evidence_path.name.replace(_EVIDENCE_SUFFIX, "")
    try:
        data = read_json(evidence_path)
    except (OSError, EOFError, ValueError, UnicodeDecodeError) as exc:
        _logger.warning("Failed to read evidence file %s: %s", evidence_path.name, exc)
        data = {}
    return {
        "dimension": dimension,
        "sourceFileCount": data.get("source_file_count"),
        "date": data.get("date"),
        "discipline": data.get("discipline"),
    }
