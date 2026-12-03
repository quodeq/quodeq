"""What a run waiting for the model server can show while it waits (pure).

A run in the model-server line (core/run/server_queue.py) is still a running
run: its state stays ``running`` and its phase is untouched. While it waits,
its status.json carries a ``queue_wait`` block, and only then, so a run that
never waited, or an older build reading the file, sees nothing new. The
block says which server, how many runs go first, who holds the server, and
whether the run stepped aside for a manual run mid-run.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from quodeq.core.run.server_queue import QueueState, ordered_waiting

QUEUE_WAIT_KEY = "queue_wait"
"""The status.json key of the block; absent while the run holds the server."""


@dataclass(frozen=True, slots=True)
class QueueHolderInfo:
    """The run using the server, as the waiting run sees it."""

    label: str
    pid: int
    exclusive: bool
    since: str


@dataclass(frozen=True, slots=True)
class QueueWait:
    """One waiting run's place in the line."""

    server: str
    ahead: int
    aside: bool
    since: str
    holder: QueueHolderInfo | None = None


def queue_wait(state: QueueState, token: str, *, server: str, aside: bool, since: str) -> QueueWait:
    """Where *token* waits in *state*: the runs before it and the holder.

    *since* is when this wait began; *aside* is True for a run that stepped
    aside mid-run rather than one waiting to start.
    """
    line = ordered_waiting(state)
    ahead = next((i for i, e in enumerate(line) if e.token == token), len(line))
    holder = None
    if state.holder is not None:
        h = state.holder.entry
        holder = QueueHolderInfo(label=h.label, pid=h.pid, exclusive=h.exclusive, since=state.holder.acquired_at)
    return QueueWait(server=server, ahead=ahead, aside=aside, since=since, holder=holder)


def queue_wait_to_dict(wait: QueueWait) -> dict[str, Any]:
    """The status.json form of *wait*."""
    out: dict[str, Any] = {"server": wait.server, "ahead": wait.ahead, "aside": wait.aside, "since": wait.since}
    if wait.holder is not None:
        h = wait.holder
        out["holder"] = {"label": h.label, "pid": h.pid, "exclusive": h.exclusive, "since": h.since}
    return out


def _holder_from_dict(d: Any) -> QueueHolderInfo | None:
    if not isinstance(d, Mapping):
        return None
    try:
        return QueueHolderInfo(
            label=str(d.get("label", "")), pid=int(d["pid"]), exclusive=bool(d.get("exclusive", False)),
            since=str(d.get("since", "")),
        )
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def queue_wait_from_dict(d: Any) -> QueueWait | None:
    """The wait a status.json block or a marker carries; None for a missing or unreadable one."""
    if not isinstance(d, Mapping):
        return None
    try:
        return QueueWait(
            server=str(d["server"]), ahead=max(0, int(d.get("ahead", 0))), aside=bool(d.get("aside", False)),
            since=str(d.get("since", "")), holder=_holder_from_dict(d.get("holder")),
        )
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
