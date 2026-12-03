"""A run's sampling temperature: the default, the range, and who takes one (pure).

Only the local model servers (Ollama, llama.cpp and oMLX) take a temperature
from the run: quodeq sends it with every call it makes to them. A CLI agent
picks its own and cloud APIs are out of scope, so a temperature set for any
other provider is refused, never quietly ignored. The UI mirrors this in
``ui/src/features/settings/temperature.js``.
"""
from __future__ import annotations

import re

from quodeq.core.run.server_queue_policy import LOCAL_SERVER_PROVIDERS

DEFAULT_TEMPERATURE = 0.1
TEMPERATURE_MIN = 0.0
TEMPERATURE_MAX = 2.0
TEMPERATURE_PROVIDERS = LOCAL_SERVER_PROVIDERS

# Plain decimals only: no sign, exponent, underscore, inf or nan, which
# float() would otherwise accept ("0_1" reads as 1.0, "-0" as -0.0).
_DECIMAL = re.compile(r"\d+(?:\.\d*)?|\.\d+")


def takes_temperature(provider: str | None) -> bool:
    """True when runs on *provider* send the run's temperature with their calls."""
    return (provider or "") in TEMPERATURE_PROVIDERS


def in_range(value: object) -> bool:
    """True when *value* is a number (not a bool) from the minimum to the maximum."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return TEMPERATURE_MIN <= value <= TEMPERATURE_MAX


def normalized(value: float) -> float:
    """*value* as a float with -0.0 folded into 0.0, so both name one temperature."""
    return float(value) + 0.0


def parse_temperature(raw: str) -> float | None:
    """*raw* as a temperature in range, or None when it is not one."""
    text = raw.strip()
    if not _DECIMAL.fullmatch(text):
        return None
    value = float(text)
    return normalized(value) if in_range(value) else None


def range_text() -> str:
    """The accepted range, as every message names it."""
    return f"from {TEMPERATURE_MIN:g} to {TEMPERATURE_MAX:g}"


def providers_text() -> str:
    """The providers that take a temperature, as every message names them."""
    return ", ".join(sorted(TEMPERATURE_PROVIDERS))
