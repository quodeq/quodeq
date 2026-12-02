"""How much of a run's work was done: files to analyse, read, failed and not reached (pure).

A dimension records one ``Coverage`` when it finishes; the run sums them.
The run figure counts file analyses (files x dimensions), since every
dimension reads the project's files on its own.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from quodeq.core.run.exit_reason import ExitReason

# Why a run or a dimension left files unread, in the words the CLI prints.
_REASON_LABELS: dict[str, str] = {
    ExitReason.TIME_LIMIT: "time limit",
    ExitReason.DEADLINE: "time limit",
    ExitReason.FAILURE_STREAK: "stopped after failures in a row",
    ExitReason.CANCELLED: "cancelled",
    "incomplete_dimensions": "dimensions not reached",
}

# Fields in constructor order, with the value a record that lacks one reads
# as: the totals are required; files_excluded came later and defaults to 0.
_FIELDS: dict[str, int | None] = {
    "files_total": None, "files_read": None, "files_failed": None, "files_excluded": 0,
}


@dataclass(frozen=True, slots=True)
class Coverage:
    """Files a dimension (or a run) had to analyse and what became of them.

    ``files_read`` are files whose analysis reached the report, cached ones
    included; ``files_failed`` were sent to the model and came back as
    errors; the rest were never reached. ``files_excluded`` sit outside
    ``files_total``: the provider can never send them (API size cap), so
    they neither count as unread nor make the coverage incomplete.
    """

    files_total: int
    files_read: int
    files_failed: int = 0
    files_excluded: int = 0

    @property
    def files_not_reached(self) -> int:
        """Files neither read nor failed: the pool stopped before them."""
        return max(0, self.files_total - self.files_read - self.files_failed)

    @property
    def complete(self) -> bool:
        """True when every file to analyse was read."""
        return self.files_read >= self.files_total

    def __add__(self, other: Coverage) -> Coverage:
        return Coverage(
            files_total=self.files_total + other.files_total,
            files_read=self.files_read + other.files_read,
            files_failed=self.files_failed + other.files_failed,
            files_excluded=self.files_excluded + other.files_excluded,
        )

    def to_dict(self) -> dict[str, int]:
        """The wire shape written to dimensions.json and status.json."""
        return {
            "files_total": self.files_total,
            "files_read": self.files_read,
            "files_failed": self.files_failed,
            "files_not_reached": self.files_not_reached,
            "files_excluded": self.files_excluded,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> Coverage | None:
        """Rebuild from ``to_dict`` output; None when *raw* is not a usable record.

        A record written before ``files_excluded`` existed reads it as 0.
        """
        if not isinstance(raw, Mapping):
            return None
        values = [raw.get(key, default) for key, default in _FIELDS.items()]
        if not all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in values):
            return None
        return cls(*values)


def run_coverage(dimensions: Iterable[Coverage | None]) -> Coverage | None:
    """The run's coverage: the sum over its dimensions.

    A dimension with no record (never reached, or interrupted before it
    wrote one) left all its files unread. Its size is taken from the
    largest dimension that did record, since every dimension of a run
    reads the same project. None when no dimension recorded anything.
    """
    entries = list(dimensions)
    recorded = [c for c in entries if c is not None]
    if not recorded:
        return None
    unrecorded = len(entries) - len(recorded)
    size = max(c.files_total for c in recorded)
    total = sum(recorded[1:], recorded[0])
    return total + Coverage(files_total=size * unrecorded, files_read=0)


def reason_label(exit_reason: str | None) -> str | None:
    """The CLI's words for why files were left unread, or None when unknown."""
    if not exit_reason:
        return None
    return _REASON_LABELS.get(exit_reason, exit_reason.replace("_", " "))


def format_coverage(coverage: Coverage, exit_reason: str | None = None, *, unit: str = "files") -> str:
    """``"15 of 50 files, 3 failed, time limit"``; a complete run reads ``"50 of 50 files"``."""
    parts = [f"{coverage.files_read} of {coverage.files_total} {unit}"]
    if coverage.files_failed:
        parts.append(f"{coverage.files_failed} failed")
    if coverage.files_excluded:
        parts.append(f"{coverage.files_excluded} excluded")
    label = reason_label(exit_reason) if not coverage.complete else None
    if label:
        parts.append(label)
    return ", ".join(parts)
