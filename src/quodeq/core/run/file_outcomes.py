"""What became of each file a dimension had to analyse (pure).

One record per file, built at the end of a dimension from the same inputs
the dimension's ``Coverage`` comes from, by the same rules:

- ``read``: a cache hit, or a file sent to the model whose latest
  ``file_done`` marker is ok;
- ``failed``: a file whose latest marker is an error;
- ``not_reached``: neither, the dimension stopped before it;
- ``excluded``: a file the provider can never send (API size cap).

So the records always add up to the dimension's coverage
(``outcome_coverage``). What the model calls say about a file (attempts,
whether an answer was cut, finish reason, time, tokens) comes from the
dimension's call log; a cache hit took no call, and a CLI provider writes
no call log, so those fields stay empty there.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any

from quodeq.core.evidence.markers import FileDoneStatus
from quodeq.core.run.call_drops import single_file_drops
from quodeq.core.run.coverage import Coverage

OUTCOME_READ = "read"
OUTCOME_FAILED = "failed"
OUTCOME_NOT_REACHED = "not_reached"
OUTCOME_EXCLUDED = "excluded"

# Token counts a provider may return per call, summed per file.
_REASONING_TOKENS = "reasoning_tokens"
_TOKEN_KEYS = ("prompt_tokens", "completion_tokens", _REASONING_TOKENS, "total_tokens")


@dataclass(frozen=True, slots=True)
class FileOutcome:
    """One file's analysis in one dimension.

    ``attempts`` counts the model calls the file was part of, a cut answer
    that was sent again included. ``duration_s`` and ``tokens`` are those
    calls' totals: a call carries several files when they fit one batch, so
    they are shared with ``batch_files - 1`` other files, not the file's own.
    """

    path: str
    dimension: str
    outcome: str
    cached: bool = False
    attempts: int | None = None
    truncated: bool = False
    retried: bool = False
    finish_reason: str | None = None
    reasoning_effort: str | None = None
    duration_s: float | None = None
    batch_files: int | None = None
    tokens: dict[str, int] | None = None
    # Findings dropped from the answers of calls that carried this file alone
    # (``core/run/call_drops``); a shared call's drops stay on its call line.
    findings_dropped: int | None = None
    drop_reasons: dict[str, int] | None = None

    def to_dict(self) -> dict[str, Any]:
        """The wire shape, one JSON line per file."""
        return asdict(self)


@dataclass(frozen=True, slots=True)
class DimensionFiles:
    """The inputs a dimension's coverage is computed from."""

    dimension: str
    files: Sequence[str]
    misses: Iterable[str]
    last_status: Mapping[str, str]
    excluded: Sequence[str] = ()


def token_counts(usage: object) -> dict[str, int] | None:
    """The token counts of a model response's ``usage``, None when it has none.

    Reasoning tokens sit under ``completion_tokens_details`` on servers that
    report them (OpenAI, some local servers).
    """
    if usage is None:
        return None
    counts = {key: getattr(usage, key, None) for key in _TOKEN_KEYS if key != _REASONING_TOKENS}
    counts[_REASONING_TOKENS] = getattr(getattr(usage, "completion_tokens_details", None), "reasoning_tokens", None)
    kept = {k: v for k, v in counts.items() if isinstance(v, int) and not isinstance(v, bool)}
    return kept or None


def _sum_tokens(calls: Sequence[Mapping[str, Any]]) -> dict[str, int] | None:
    totals: dict[str, int] = {}
    for call in calls:
        usage = call.get("usage")
        if not isinstance(usage, Mapping):
            continue
        for key in _TOKEN_KEYS:
            value = usage.get(key)
            if isinstance(value, int) and not isinstance(value, bool):
                totals[key] = totals.get(key, 0) + value
    return totals or None


def _call_fields(calls: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The call-derived fields of one file, from the calls it was part of (in order)."""
    if not calls:
        return {}
    last = calls[-1]
    dropped, reasons = single_file_drops(calls)
    durations = [c["duration_s"] for c in calls if isinstance(c.get("duration_s"), (int, float))]
    return {
        "attempts": len(calls),
        "truncated": any(bool(c.get("truncated")) for c in calls),
        "retried": len(calls) > 1,
        "finish_reason": last.get("finish_reason"),
        "reasoning_effort": last.get("reasoning_effort"),
        "duration_s": round(sum(durations), 3) if durations else None,
        "batch_files": len(last.get("files") or ()),
        "tokens": _sum_tokens(calls),
        "findings_dropped": dropped,
        "drop_reasons": reasons,
    }


def calls_by_file(calls: Iterable[Mapping[str, Any]]) -> dict[str, list[Mapping[str, Any]]]:
    """The call log grouped by file, each file's calls in log order."""
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for call in calls:
        for path in call.get("files") or ():
            if isinstance(path, str):
                grouped.setdefault(path, []).append(call)
    return grouped


def _outcome(path: str, dim: DimensionFiles, misses: set[str]) -> str:
    status = dim.last_status.get(path)
    if path not in misses or status == FileDoneStatus.OK:
        return OUTCOME_READ
    return OUTCOME_FAILED if status == FileDoneStatus.ERROR else OUTCOME_NOT_REACHED


def build_file_outcomes(
    dim: DimensionFiles, calls: Iterable[Mapping[str, Any]] = (),
) -> list[FileOutcome]:
    """One record per file of *dim*, then one per excluded file."""
    misses = set(dim.misses)
    by_file = calls_by_file(calls)
    records = [
        FileOutcome(
            path=path, dimension=dim.dimension, outcome=_outcome(path, dim, misses),
            cached=path not in misses, **_call_fields(by_file.get(path, [])),
        )
        for path in dim.files
    ]
    records.extend(
        FileOutcome(path=path, dimension=dim.dimension, outcome=OUTCOME_EXCLUDED)
        for path in dim.excluded
    )
    return records


def outcome_coverage(records: Iterable[FileOutcome]) -> Coverage:
    """The coverage the records add up to; equals the dimension's own."""
    counts = {OUTCOME_READ: 0, OUTCOME_FAILED: 0, OUTCOME_NOT_REACHED: 0, OUTCOME_EXCLUDED: 0}
    for record in records:
        counts[record.outcome] += 1
    return Coverage(
        files_total=counts[OUTCOME_READ] + counts[OUTCOME_FAILED] + counts[OUTCOME_NOT_REACHED],
        files_read=counts[OUTCOME_READ],
        files_failed=counts[OUTCOME_FAILED],
        files_excluded=counts[OUTCOME_EXCLUDED],
    )
