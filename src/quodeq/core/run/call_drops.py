"""What became of the findings in one model answer (pure).

Parsing keeps the findings that validate and drops the rest with a reason
(``field:error_type``); routing then drops a finding already written
(``duplicate``). A finding that names a file the call did not carry is
written as it is, so it is counted (``outside_call``) and not dropped. A
bare file name (``a.py``) that matches the name of a carried path counts as
carried, as routing resolves it, so an answer that was not routed (cut, and
sent again) is counted the same way.

Per call: ``parsed`` finding-shaped values in the answer, ``repaired``
findings the snippet re-ask added, ``valid`` after both, ``kept``
(written), ``dropped`` and ``reasons``. ``dropped`` counts the answer's own
findings that failed validation, a snippetless one the re-ask recovered
included (its recovery is in ``repaired``), plus routing's duplicates, so
``parsed + repaired == kept + dropped`` (``valid + dropped`` before
routing, and for an answer that was not written). A reason counts a failed
constraint, so one invalid finding that fails several adds to several
reasons. ``kept`` is None for an answer that was not written (cut, and its
files are sent again).
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

REASON_DUPLICATE = "duplicate"


def _carried(file: object, carried: set[str], names: set[str]) -> bool:
    if not isinstance(file, str):
        return False
    return file in carried or ("/" not in file and file in names)


def call_drops(
    parse: Mapping[str, Any] | None, *, written: int | None,
    files: Sequence[str], findings: Iterable[Mapping[str, Any]],
) -> dict[str, Any] | None:
    """The call's finding accounting, None when no answer was parsed."""
    if parse is None:
        return None
    valid = int(parse.get("valid") or 0)
    reasons = {str(k): int(v) for k, v in (parse.get("reasons") or {}).items()}
    duplicates = max(0, valid - written) if written is not None else 0
    if duplicates:
        reasons[REASON_DUPLICATE] = reasons.get(REASON_DUPLICATE, 0) + duplicates
    carried = set(files)
    names = {path.replace("\\", "/").rsplit("/", 1)[-1] for path in files}
    return {
        "parsed": int(parse.get("parsed") or 0),
        "valid": valid,
        "repaired": int(parse.get("repaired") or 0),
        "kept": written,
        "dropped": int(parse.get("dropped") or 0) + duplicates,
        "reasons": reasons,
        "outside_call": sum(1 for f in findings if not _carried(f.get("file"), carried, names)),
    }


def single_file_drops(calls: Sequence[Mapping[str, Any]]) -> tuple[int | None, dict[str, int] | None]:
    """A file's dropped findings and their reasons, from the calls that carried it alone.

    A call with several files cannot say which file a dropped finding was
    about, so those stay on the call line only. None when no single-file
    call of the file has drop accounting.
    """
    total: int | None = None
    reasons: dict[str, int] = {}
    for call in calls:
        drops = call.get("drops")
        if len(call.get("files") or ()) != 1 or not isinstance(drops, Mapping):
            continue
        total = (total or 0) + int(drops.get("dropped") or 0)
        for reason, count in (drops.get("reasons") or {}).items():
            reasons[reason] = reasons.get(reason, 0) + int(count)
    return total, (reasons if total is not None else None)
