"""Which servers have a queue, how a run asks for its place, and what the run records (pure).

Only API providers that are local model servers are queued: Ollama, oMLX
and llama.cpp, and any other API provider whose address is this machine.
CLI providers and cloud APIs serve many clients at once and are left alone.

The queue is keyed by the server's address (scheme, host and port), so two
providers pointed at the same server share one line, and ``localhost``,
``127.0.0.1`` and ``::1`` are the same server.
"""
from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from quodeq.core.run.server_queue import QueueClass
from quodeq.core.types.provider import Provider, ProviderType

_OMLX = "omlx"  # a provider-config id with no Provider member (see core/types/provider)
LOCAL_SERVER_PROVIDERS = frozenset({Provider.OLLAMA, Provider.LLAMACPP, _OMLX})
_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
_LOOPBACK_KEY_HOST = "localhost"
_DEFAULT_PORTS = {"http": 80, "https": 443}

QUEUE_SETTINGS_KEY = "queue"


def _host(api_base: str) -> str:
    return (urlsplit(api_base).hostname or "").lower()


def is_queued_server(provider_type: str | None, provider_id: str | None, api_base: str | None) -> bool:
    """True when runs on this provider and address go through the queue."""
    if provider_type != ProviderType.API or not api_base:
        return False
    return (provider_id or "") in LOCAL_SERVER_PROVIDERS or _host(api_base) in _LOOPBACK_HOSTS


def server_key(api_base: str) -> str:
    """The queue's name for the server at *api_base*: ``scheme://host:port``, path dropped."""
    parts = urlsplit(api_base)
    scheme = (parts.scheme or "http").lower()
    host = _host(api_base)
    if host in _LOOPBACK_HOSTS:
        host = _LOOPBACK_KEY_HOST
    port = parts.port or _DEFAULT_PORTS.get(scheme, 0)
    return f"{scheme}://{host}:{port}"


def parse_queue_class(value: str | None) -> QueueClass | None:
    """*value* as a queue class (any case), or None when it is not one."""
    try:
        return QueueClass((value or "").strip().lower())
    except ValueError:
        return None


class QueueOutcome(enum.StrEnum):
    """How the run's turn ended: it held the server, or it never started."""

    HELD = "held"
    TIMED_OUT = "timed_out"
    UNAVAILABLE = "unavailable"


@dataclass(slots=True)
class QueueStats:
    """What the queue did to one run, for its settings record.

    ``waited_s`` is the wait before the run started; each yield adds one
    ``[left_at, back_at]`` pair (ISO times) and its seconds to ``yielded_s``.
    ``model_load_s`` is the model load a CI run asked for once it held the
    server (``QUODEQ_WARM_MODEL``), None when there was none.
    """

    server: str
    queue_class: QueueClass
    exclusive: bool
    waited_s: float = 0.0
    outcome: QueueOutcome = QueueOutcome.HELD
    yielded_s: float = 0.0
    yield_intervals: list[tuple[str, str]] = field(default_factory=list)
    waited_behind: int = 0
    model_load_s: float | None = None

    def add_yield(self, left_at: str, back_at: str, seconds: float) -> None:
        """Count one step aside, from *left_at* to *back_at*."""
        self.yield_intervals.append((left_at, back_at))
        self.yielded_s += seconds


def queue_settings(stats: QueueStats) -> dict[str, Any]:
    """The ``queue`` block of ``settings.json``.

    Model time is the run's wall time minus ``waited_s`` (when the run's
    clock started before the wait) and minus ``yielded_s``.
    """
    return {
        "server": stats.server,
        "class": str(stats.queue_class),
        "exclusive": stats.exclusive,
        "waited_s": round(stats.waited_s, 3),
        "outcome": str(stats.outcome),
        "yields": len(stats.yield_intervals),
        "yielded_s": round(stats.yielded_s, 3),
        "yield_intervals": [list(pair) for pair in stats.yield_intervals],
        "waited_behind": stats.waited_behind,
        "model_load_s": None if stats.model_load_s is None else round(stats.model_load_s, 3),
    }
