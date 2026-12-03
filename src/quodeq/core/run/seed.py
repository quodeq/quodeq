"""A run's sampling seed: the range and who takes one (pure).

Only the local model servers (Ollama, llama.cpp and oMLX) take a seed from
the run: quodeq sends the same seed with every call it makes to them, as the
request's ``seed`` field. There is no default: with no seed set, quodeq sends
none, exactly as before seeds could be set. A seed set for any other provider
is refused, never quietly ignored.

A seed makes answers repeat only on models and servers that honour it; some
still vary with a fixed seed (measured: an MLX model served by Ollama).
"""
from __future__ import annotations

from quodeq.core.run.server_queue_policy import LOCAL_SERVER_PROVIDERS

SEED_MIN = 0
# llama.cpp keeps the seed as an unsigned 32-bit number and reads
# 4294967295 (0xFFFFFFFF) as "pick a random seed", so the largest seed every
# local server takes as a fixed one is 2**32 - 2. Ollama takes any int.
SEED_MAX = 2**32 - 2
SEED_PROVIDERS = LOCAL_SERVER_PROVIDERS
# Longer digit strings are out of range anyway; checked before int(), which
# refuses strings of more than 4300 digits with an error of its own.
_SEED_MAX_DIGITS = len(str(SEED_MAX))


def takes_seed(provider: str | None) -> bool:
    """True when runs on *provider* send the run's seed with their calls."""
    return (provider or "") in SEED_PROVIDERS


def parse_seed(raw: str) -> int | None:
    """*raw* as a seed in range, or None when it is not one.

    Plain digits only: no sign, underscore, decimal point or exponent, which
    int() would otherwise accept ("+1", "1_0") or reject only sometimes.
    Leading zeros are fine; the digits after them are never longer than
    the largest seed's.
    """
    text = raw.strip()
    digits = text.lstrip("0") or "0"
    if not (text.isascii() and text.isdigit()) or len(digits) > _SEED_MAX_DIGITS:
        return None
    value = int(digits)
    return value if SEED_MIN <= value <= SEED_MAX else None


def range_text() -> str:
    """The accepted range, as every message names it."""
    return f"a whole number from {SEED_MIN} to {SEED_MAX}"


def providers_text() -> str:
    """The providers that take a seed, as every message names them."""
    return ", ".join(sorted(SEED_PROVIDERS))
