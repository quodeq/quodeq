"""Typed reads of one JSON object of a plan, collecting every problem instead of stopping at the first.

A ``Section`` wraps one mapping (the plan, its ``settings``, its
``validity``...) and the dotted place it sits at, so every message says
where the problem is: ``settings.time_limit_s must be a whole number of at
least 1, got 0``. A read that fails records the problem and returns None;
the caller raises once, with all of them.
"""
from __future__ import annotations

import difflib
import math
from collections.abc import Mapping
from typing import Any

COMMENT_PREFIX = "_"  # a top-level key starting with "_" is a comment ("_comment"), never read


def kind_of(value: Any) -> str:
    """The JSON name of a value's type, for messages."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true/false"
    if isinstance(value, (int, float)):
        return "a number"
    if isinstance(value, str):
        return "text"
    if isinstance(value, list):
        return "a list"
    return "an object" if isinstance(value, Mapping) else type(value).__name__


def is_whole(value: Any) -> bool:
    """True for a JSON integer. ``true``/``false`` are not numbers here, though Python says so."""
    return isinstance(value, int) and not isinstance(value, bool)


class Section:
    """One object of the plan, read key by key."""

    def __init__(self, data: Mapping[str, Any], where: str, problems: list[str]) -> None:
        self.data = data
        self.where = where
        self.problems = problems

    def place(self, key: str) -> str:
        """The dotted place of *key*: ``settings.provider``, or ``name`` at the top."""
        return f"{self.where}.{key}" if self.where else key

    def problem(self, text: str) -> None:
        """Record one problem; the plan is refused once every key has been read."""
        self.problems.append(text)

    def check_keys(self, known: tuple[str, ...], *, comments: bool = False) -> None:
        """Every key must be one of *known*; a near miss names the key it probably meant."""
        for key in self.data:
            if key in known or (comments and str(key).startswith(COMMENT_PREFIX)):
                continue
            guess = difflib.get_close_matches(str(key), known, n=1)
            hint = f" (did you mean {guess[0]!r}?)" if guess else ""
            self.problem(f"{self.place(str(key))} is not a plan key{hint}; known keys: {', '.join(known)}")

    def present(self, key: str, *, required: bool) -> bool:
        """True when *key* holds a value. A missing required key is a problem; null counts as missing."""
        if self.data.get(key) is not None:
            return True
        if required:
            self.problem(f"{self.place(key)} is missing")
        return False

    def text(self, key: str, *, required: bool = True) -> str | None:
        """A non-blank string, stripped."""
        if not self.present(key, required=required):
            return None
        value = self.data[key]
        if not isinstance(value, str) or not value.strip():
            self.problem(f"{self.place(key)} must be non-empty text, got {kind_of(value)}")
            return None
        return value.strip()

    def whole(self, key: str, *, minimum: int | None = None, required: bool = True) -> int | None:
        """An integer, at least *minimum* when given."""
        if not self.present(key, required=required):
            return None
        value = self.data[key]
        if not is_whole(value) or (minimum is not None and value < minimum):
            bound = f" of at least {minimum}" if minimum is not None else ""
            self.problem(f"{self.place(key)} must be a whole number{bound}, got {value!r}")
            return None
        return value

    def number(self, key: str, *, required: bool = False) -> float | None:
        """A finite number, kept as a float so 1 and 1.0 are the same plan."""
        if not self.present(key, required=required):
            return None
        value = self.data[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            self.problem(f"{self.place(key)} must be a number, got {value!r}")
            return None
        return float(value)

    def flag(self, key: str) -> bool | None:
        """A required true/false."""
        if not self.present(key, required=True):
            return None
        value = self.data[key]
        if not isinstance(value, bool):
            self.problem(f"{self.place(key)} must be true or false, got {kind_of(value)}")
            return None
        return value

    def items(self, key: str, *, required: bool = True, empty_ok: bool = False) -> list[Any] | None:
        """A list, non-empty unless *empty_ok*."""
        if not self.present(key, required=required):
            return None
        value = self.data[key]
        if not isinstance(value, list):
            self.problem(f"{self.place(key)} must be a list, got {kind_of(value)}")
            return None
        if not value and not empty_ok:
            self.problem(f"{self.place(key)} must not be empty")
            return None
        return value

    def child(self, key: str, *, required: bool = True) -> Section | None:
        """The object under *key*, as a Section of its own."""
        if not self.present(key, required=required):
            return None
        value = self.data[key]
        if not isinstance(value, Mapping):
            self.problem(f"{self.place(key)} must be an object, got {kind_of(value)}")
            return None
        return Section(value, self.place(key), self.problems)


def unique_texts(values: list[Any], where: str, problems: list[str]) -> tuple[str, ...] | None:
    """*values* as non-blank strings with no repeats, or None after recording why not."""
    bad = [v for v in values if not isinstance(v, str) or not v.strip()]
    if bad:
        problems.append(f"{where} must hold only non-empty text, got {bad!r}")
        return None
    repeated = sorted({v for v in values if values.count(v) > 1})
    if repeated:
        problems.append(f"{where} repeats {repeated!r}")
        return None
    return tuple(values)
