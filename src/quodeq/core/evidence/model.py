"""Evidence model — dataclasses for principles and evaluation output.

Judgment is re-exported from quodeq.core.events.models, where the canonical
type lives (the Event Log is the source of truth per ADR 0001).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

# Re-exported for backward compatibility with callers that still import
# Judgment from this module.
from quodeq.core.events.models import Judgment as Judgment
from quodeq.core.run.coverage import Coverage
from quodeq.core.types.scoring import ConfidenceLevel

DEFAULT_WEIGHT = "Medium (x2)"
_HIGH_CONFIDENCE_THRESHOLD = 10  # minimum total instances for "high" confidence
_MEDIUM_CONFIDENCE_THRESHOLD = 5  # minimum total instances for "medium" confidence
# A 5-file project can never produce 5 instances of every principle; the
# fixed threshold above hides genuine findings as "Insufficient" on small
# projects. Scale the threshold down by source-file count, capped at the
# defaults so larger projects keep their existing bar.
_HIGH_INSTANCES_PER_FILE = 0.2  # 1 instance per 5 files for high confidence
_MEDIUM_INSTANCES_PER_FILE = 0.1  # 1 instance per 10 files for medium confidence
_MIN_HIGH_INSTANCES = 2  # absolute floor — never trust "high" on a single sample
_MIN_MEDIUM_INSTANCES = 1  # absolute floor — at least one finding to be "medium"
_LOW_CONF_MAJORITY_DIVISOR = 2  # denominator for "low confidence majority" threshold
PERCENT_SCALE = 100


def compute_coverage_pct(files_read: int, source_file_count: int) -> float:
    """Return coverage percentage, or 0.0 when there are no source files."""
    if source_file_count > 0:
        return round(files_read / source_file_count * PERCENT_SCALE, 1)
    return 0.0


def violations_per_100_files(count: int, files_read: int | None) -> float | None:
    """Violations per 100 files read, one decimal; None when nothing was read.

    Volume next to the grade: the grade deducts per distinct violation type,
    so this is what shows a bucket shrinking between runs (taxonomy spec
    2026-09-15, section 5).
    """
    if not files_read or files_read <= 0:
        return None
    return round(PERCENT_SCALE * count / files_read, 1)


def classify_confidence_level(
    n_violations: int,
    n_compliance: int,
    *,
    scale_multiplier: int = 1,
    source_file_count: int = 0,
) -> str:
    """Return ``"high" | "medium" | "low"`` for a principle's evidence size.

    Mirrors ``PrincipleEvidence.compute_metrics`` but exposed as a pure
    function so the SQL projector and the CLI engine carry the same level:
    it is the thin-evidence marker both attach to a scored principle, keeping
    the dashboard's overlaid SQL grades and the CLI's report on one formula.
    """
    base_high = _HIGH_CONFIDENCE_THRESHOLD * scale_multiplier
    base_medium = _MEDIUM_CONFIDENCE_THRESHOLD * scale_multiplier
    if source_file_count > 0:
        high_threshold = max(
            _MIN_HIGH_INSTANCES,
            min(base_high, math.ceil(source_file_count * _HIGH_INSTANCES_PER_FILE)),
        )
        medium_threshold = max(
            _MIN_MEDIUM_INSTANCES,
            min(base_medium, math.ceil(source_file_count * _MEDIUM_INSTANCES_PER_FILE)),
        )
    else:
        high_threshold = base_high
        medium_threshold = base_medium

    total = n_violations + n_compliance
    if total >= high_threshold:
        return ConfidenceLevel.HIGH
    if total >= medium_threshold:
        return ConfidenceLevel.MEDIUM
    return ConfidenceLevel.LOW


@dataclass
class PrincipleEvidence:
    """Aggregated evidence for a single practice/principle."""
    practice_id: str
    display_name: str
    dimension: str
    severity: str
    weight: str = DEFAULT_WEIGHT
    violations: list[dict] = field(default_factory=list)
    compliance: list[dict] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)
    # Violations the project dismissed: no penalty, still observed by the grade.
    dismissed: list[dict] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.practice_id:
            raise ValueError("PrincipleEvidence requires a practice_id")

    def add_violations(self, items: list[dict]) -> None:
        """Append violation findings and recompute metrics."""
        self.violations.extend(items)
        self.compute_metrics()

    def add_compliance(self, items: list[dict]) -> None:
        """Append compliance findings and recompute metrics."""
        self.compliance.extend(items)
        self.compute_metrics()

    def merge_findings(self, other: PrincipleEvidence) -> None:
        """Merge another PrincipleEvidence's findings into this one."""
        self.violations.extend(other.violations)
        self.compliance.extend(other.compliance)
        self.compute_metrics()

    def compute_metrics(self, scale_multiplier: int = 1, source_file_count: int = 0) -> None:
        """Calculate compliance percentage and confidence level from violation/compliance counts.

        Confidence-level computation is shared with the SQL projector via
        ``classify_confidence_level`` so both engines apply the same
        Insufficient rule.
        """
        n_violations = len(self.violations)
        n_compliance = len(self.compliance)
        total = n_violations + n_compliance
        pct = round(n_compliance / total * PERCENT_SCALE, 1) if total > 0 else 0.0
        confidence = classify_confidence_level(
            n_violations, n_compliance,
            scale_multiplier=scale_multiplier,
            source_file_count=source_file_count,
        )

        self.metrics = {
            "total_instances": total,
            "compliant": n_compliance,
            "violating": n_violations,
            "compliance_percentage": pct,
            "confidence_level": confidence,
            "is_balanced": n_violations > 0 and n_compliance > 0,
        }


@dataclass
class Evidence:
    """Complete evaluation output for one run."""
    repository: str
    language: str
    date: str
    source_file_count: int
    files_read: int
    coverage_pct: float
    principles: dict[str, PrincipleEvidence] = field(default_factory=dict)
    dismissed_count: int = 0
    # Findings excluded for naming a principle outside the dimension's standard.
    # Trust metadata alongside coverage_pct: it does not affect the score, it
    # says how much of the evidence reached scoring at all.
    quarantined_count: int = 0
    meta: dict = field(default_factory=dict)
    module: str = ""
    exit_reason: str | None = None
    # Files sent to the model whose analysis came back as an error. Beside
    # files_read it splits the unread files into failed and never reached.
    files_failed: int = 0
    # Files this dimension was asked to analyse. None means the whole
    # project (source_file_count); a diff run asks for the changed files only.
    files_total: int | None = None
    # Files the provider can never send (size cap), outside files_total.
    files_excluded: int = 0
    # Source lines in the project, recorded beside source_file_count as history
    # for a later denominator study. Never read by scoring.
    source_line_count: int | None = None

    def summary(self) -> dict:
        """Return an aggregate summary of findings, confidence, and balance across all principles."""
        total = sum(p.metrics.get("total_instances", 0) for p in self.principles.values())
        low_conf = [k for k, p in self.principles.items() if p.metrics.get("confidence_level") == ConfidenceLevel.LOW]
        unbalanced = [k for k, p in self.principles.items() if not p.metrics.get("is_balanced", True)]
        return {
            "total_findings": total,
            "principles_count": len(self.principles),
            "low_confidence_principles": low_conf,
            "unbalanced_principles": unbalanced,
            "overall_confidence": (
                ConfidenceLevel.LOW if len(low_conf) > len(self.principles) / _LOW_CONF_MAJORITY_DIVISOR
                else ConfidenceLevel.MEDIUM if low_conf
                else ConfidenceLevel.HIGH
            ),
            "dismissed_count": self.dismissed_count,
        }

    def to_evidence_dict(self) -> dict:
        """Convert to the dict shape that run_scoring() expects.

        Delegates to the module-level :func:`evidence_to_scoring_dict`
        so that serialization logic is not coupled to the entity itself.
        """
        return evidence_to_scoring_dict(self)


def evidence_coverage(evidence: Evidence) -> Coverage | None:
    """The dimension's file counts, or None when it has no file total to measure against."""
    total = evidence.files_total if evidence.files_total is not None else evidence.source_file_count
    coverage = Coverage.from_dict({
        "files_total": total, "files_read": evidence.files_read, "files_failed": evidence.files_failed,
        "files_excluded": evidence.files_excluded,
    })
    return coverage if coverage is not None and coverage.files_total > 0 else None


def evidence_to_scoring_dict(evidence: Evidence) -> dict:
    """Serialize an Evidence instance into the dict shape that run_scoring() expects.

    Kept as a standalone function so adapter/engine layers can call it
    without depending on the entity method.
    """
    principles = {}
    for key, pe in evidence.principles.items():
        principles[key] = {
            "display_name": pe.display_name,
            "weight": pe.weight,
            "violations": pe.violations,
            "compliance": pe.compliance,
            "metrics": pe.metrics,
            "dismissed": pe.dismissed,
        }
    result = {
        "repository": evidence.repository,
        "discipline": evidence.language.title(),
        "date": evidence.date,
        "source_file_count": evidence.source_file_count,
        "source_line_count": evidence.source_line_count,
        "files_read": evidence.files_read,
        "files_failed": evidence.files_failed,
        "files_total": evidence.files_total,
        "files_excluded": evidence.files_excluded,
        "coverage_pct": evidence.coverage_pct,
        "quarantined_count": evidence.quarantined_count,
        "exit_reason": evidence.exit_reason,
        "meta": evidence.meta,
        "principles": principles,
        "evidence_summary": evidence.summary(),
    }
    if evidence.module:
        result["module"] = evidence.module
    return result
