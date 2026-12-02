"""The tail-repetition measure tells a loop from a long answer; clipping keeps head and tail."""
from __future__ import annotations

import json

from quodeq.core.run.cut_answers import clip, cut_stream, tail_repetition

_WORDS = (
    "request parameter reaches query builder without binding cookie session token header value "
    "handler writes response escaped unescaped path file stream reader buffer cipher hash salt "
    "random seed user input servlet attribute redirect target validation length check bound "
    "loop index array copy close resource leak exception swallowed logged printed trace"
).split()


def _sentence(seed: int, words: int = 14) -> str:
    """A deterministic sentence that differs from every other seed's."""
    state = seed * 2654435761 % 2**32
    out = []
    for _ in range(words):
        state = (state * 1103515245 + 12345) % 2**31
        out.append(_WORDS[state % len(_WORDS)])
    return " ".join(out).capitalize() + f" (case {seed})."


def _finding(i: int, **overrides) -> dict:
    return {"req": f"S-{i % 9}", "t": "violation", "line": 10 + 7 * i, "severity": "major",
            "file": "src/main/java/org/owasp/benchmark/testcode/BenchmarkTest00042.java",
            "snippet": _sentence(1000 + i, 8), "reason": _sentence(i), **overrides}


def test_loops_score_close_to_one():
    exact = "I need to check the file again before I answer. " * 400
    same_finding = json.dumps({"findings": [_finding(0)] * 80})
    moving_line = json.dumps({"findings": [_finding(0, line=i) for i in range(80)]})
    thinking = ("Wait, let me re-check the handler. " + " ".join(_sentence(i) for i in range(5)) + " ") * 20
    for text in (exact, same_finding, moving_line, thinking):
        assert tail_repetition(text) >= 0.95


def test_text_that_does_not_repeat_scores_close_to_zero():
    prose = " ".join(_sentence(i) for i in range(300))
    assert tail_repetition(prose) <= 0.05


def test_distinct_findings_for_one_file_sit_in_between():
    answer = json.dumps({"findings": [_finding(i) for i in range(80)]})
    assert 0.2 <= tail_repetition(answer) <= 0.7


def test_the_measure_is_deterministic_and_bounded():
    text = " ".join(_sentence(i) for i in range(50)) + "abc" * 3000
    assert tail_repetition(text) == tail_repetition(text)
    assert tail_repetition("") is None and tail_repetition("short") is None
    assert tail_repetition("x" * 64) is None and tail_repetition("x" * 65) == 1.0


def test_the_cut_fell_in_the_answer_when_it_had_begun():
    assert cut_stream("{\"findings\": [", "thought") == ("text", "{\"findings\": [")
    assert cut_stream("  ", "thought") == ("reasoning", "thought")


def test_clip_keeps_head_and_mostly_tail():
    text = "H" * 100 + "m" * 1000 + "T" * 400
    kept, omitted = clip(text, 500)
    assert len(kept) == 500 and omitted == 1000
    assert kept.startswith("H" * 100) and kept.endswith("T" * 400)
    assert clip("small", 500) == ("small", 0)
