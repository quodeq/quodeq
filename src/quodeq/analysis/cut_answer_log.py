"""Keep the text of answers the output cap cut, and say on the call line what it looked like.

For a call whose answer ended with ``finish_reason == "length"`` the call
line gets ``tail_repetition`` (``core/run/cut_answers``, null when the
stream is too short to measure) of the stream the cap fell in (``tail_stream``: ``text`` or ``reasoning``), so a loop shows
without opening anything, and ``cut_answer``: where its text was kept
(``file_records/<dim>.cut/<n>.json``), how long each stream was and
whether it was clipped, or ``skipped`` with why when the run's budget for
cut answers was spent. ``runaway`` is on every line: a call that carried
one file and still hit the cap.

The kept text is secret-redacted the same way source code is before it is
sent (``core/secret_scan``), and each stream is clipped to
``STREAM_MAX_CHARS``; a cut at 32k tokens (~130 KB) fits whole.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from quodeq.core.run.cut_answers import clip, cut_stream, tail_repetition
from quodeq.core.secret_scan import redact
from quodeq.data.fs.file_records_store import write_cut_answer

STREAM_MAX_CHARS = 200_000


def cut_answer_fields(
    run_dir: Path, dimension: str, files: Sequence[str], *, model: str,
    truncated: bool, cut: Mapping[str, str] | None,
) -> dict[str, Any]:
    """The call line's ``runaway``, and for a cut answer the fields above (keeping its text)."""
    fields: dict[str, Any] = {"runaway": bool(truncated and len(files) == 1)}
    if not cut:
        return fields
    raw_text, raw_reasoning = cut.get("text") or "", cut.get("reasoning") or ""
    stream_name, stream = cut_stream(raw_text, raw_reasoning)
    fields["tail_stream"] = stream_name
    fields["tail_repetition"] = tail_repetition(stream)
    text, text_omitted = clip(redact(raw_text), STREAM_MAX_CHARS)
    reasoning, reasoning_omitted = clip(redact(raw_reasoning), STREAM_MAX_CHARS)
    lengths = {"text_chars": len(raw_text), "reasoning_chars": len(raw_reasoning)}
    path, skipped = write_cut_answer(run_dir, dimension, {
        "dimension": dimension, "files": list(files), "model": model, "finish_reason": "length",
        **lengths, "text_omitted_chars": text_omitted, "reasoning_omitted_chars": reasoning_omitted,
        "secrets_redacted": True, "text": text, "reasoning": reasoning,
    })
    fields["cut_answer"] = {"path": path, **lengths, "clipped": bool(text_omitted or reasoning_omitted)}
    if skipped:
        fields["cut_answer"]["skipped"] = skipped
    return fields
