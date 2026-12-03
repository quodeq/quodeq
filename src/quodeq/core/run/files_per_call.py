"""How many files share one model call on the API path (pure).

On the API path (local model servers and cloud APIs) an agent takes the next
files off its dimension's queue and sends them together in one model call,
within the size budget. QUODEQ_FILES_PER_CALL lowers that count: with 1,
every call of the run carries exactly one file, including the files re-sent
after a cut-off answer. It never raises the count, so the default is also
the maximum.

Unset, or set to the default, keeps the batching exactly as it was. A CLI
agent takes its files through its own queue tool and reads them in one
conversation, so the setting has no effect there and is refused for it,
never quietly ignored.
"""
from __future__ import annotations

from quodeq.core.types.provider import ProviderType

FILES_PER_CALL_MIN = 1
FILES_PER_CALL_MAX = 3
DEFAULT_FILES_PER_CALL = FILES_PER_CALL_MAX
# Longer digit strings are out of range anyway; checked before int(), which
# refuses strings of more than 4300 digits with an error of its own.
_MAX_DIGITS = len(str(FILES_PER_CALL_MAX))


def takes_files_per_call(provider_type: str | None) -> bool:
    """True when runs on a provider of *provider_type* batch their own calls."""
    return provider_type == ProviderType.API


def parse_files_per_call(raw: str) -> int | None:
    """*raw* as a file count in range, or None when it is not one.

    Plain digits only: no sign, underscore, decimal point or exponent.
    Leading zeros are fine; the digits after them are never longer than the
    largest count's.
    """
    text = raw.strip()
    digits = text.lstrip("0") or "0"
    if not (text.isascii() and text.isdigit()) or len(digits) > _MAX_DIGITS:
        return None
    value = int(digits)
    return value if FILES_PER_CALL_MIN <= value <= FILES_PER_CALL_MAX else None


def is_files_per_call(value: object) -> bool:
    """True when *value* is a file count in range (an int, never a bool)."""
    if isinstance(value, bool) or not isinstance(value, int):
        return False
    return FILES_PER_CALL_MIN <= value <= FILES_PER_CALL_MAX


def call_file_cap(value: int | None) -> int | None:
    """The per-call file cap batching applies for *value*.

    None (unset) and the default both give None: the batching, the cache
    keys and the record stay what they were before the count could be set.
    """
    return None if value is None or value == DEFAULT_FILES_PER_CALL else value


def call_file_limit(value: int | None, *, queued: bool) -> int | None:
    """The most files one call of a dimension can carry, as its record states it.

    The cap when *value* sets one. Otherwise the default when the files come
    off a queue, and None (no count limit, only the size budget) for the
    single-agent run without a queue.
    """
    cap = call_file_cap(value)
    if cap is not None:
        return cap
    return DEFAULT_FILES_PER_CALL if queued else None


def range_text() -> str:
    """The accepted range, as every message names it."""
    return f"a whole number from {FILES_PER_CALL_MIN} to {FILES_PER_CALL_MAX}"
