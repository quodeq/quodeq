"""Answers cut by the output cap: how repetitive their tail is, and how they are kept (pure).

An answer that ends with ``finish_reason == "length"`` is either a long
answer that ran out of room or a model stuck in a loop. ``tail_repetition``
tells them apart without opening the kept text: the share of the last
``TAIL_CHARS`` characters covered by a ``NGRAM_CHARS``-character window
that occurs at least twice in that tail. Digit runs are folded to one
``0`` first, so a loop that changes only a number per turn (``"line": 41``,
``"line": 42``) still reads as a loop. A tail too short to hold two windows
(under ``NGRAM_CHARS + 1`` characters, empty included) is not measurable:
None, not 0.0, which would read as "no repetition".

What the number looks like (measured on synthetic answers, see the tests):
a loop of any period up to half the tail scores close to 1.0; prose, code
or thinking that does not repeat scores close to 0.0; a list of distinct
findings for one file sits around 0.4 to 0.6, since every finding repeats
the same JSON keys and file path and only its snippet and reason differ.

``clip`` bounds a kept text: past ``limit`` characters it keeps the head
and, mostly, the tail, where a loop shows, and says how much it left out.
"""
from __future__ import annotations

import re

TAIL_CHARS = 8000
NGRAM_CHARS = 64
_DIGITS = re.compile(r"[0-9]+")
# What a clipped text keeps of its start; the rest of the limit goes to its end.
_HEAD_SHARE = 0.2


def tail_repetition(text: str, *, tail_chars: int = TAIL_CHARS, ngram: int = NGRAM_CHARS) -> float | None:
    """Share (0.0 to 1.0) of *text*'s tail covered by windows that recur in it, None when too short."""
    tail = _DIGITS.sub("0", text[-tail_chars:])
    n = len(tail) - ngram + 1
    if n < 2:  # noqa: PLR2004 -- a repeat needs two windows
        return None
    counts: dict[str, int] = {}
    for i in range(n):
        gram = tail[i:i + ngram]
        counts[gram] = counts.get(gram, 0) + 1
    covered = 0
    covered_to = 0  # windows are visited left to right, so coverage only grows rightwards
    for i in range(n):
        if counts[tail[i:i + ngram]] > 1:
            covered += i + ngram - max(i, covered_to)
            covered_to = i + ngram
    return round(covered / len(tail), 3)


def cut_stream(text: str, reasoning: str) -> tuple[str, str]:
    """``("text", text)`` when the answer had begun, else ``("reasoning", reasoning)``.

    A server that streams thinking first writes the answer after it, so the
    cap fell in the answer when there is any, else in the thinking.
    """
    return ("text", text) if text.strip() else ("reasoning", reasoning)


def clip(text: str, limit: int) -> tuple[str, int]:
    """*text* cut to at most *limit* characters, and how many were left out."""
    if len(text) <= limit:
        return text, 0
    head = int(limit * _HEAD_SHARE)
    tail = limit - head
    return text[:head] + text[len(text) - tail:], len(text) - limit
