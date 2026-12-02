"""Who uses a local model server next, and when a running evaluation steps aside (pure).

Two quodeq evaluations never share a local model server: one run holds it,
the others wait in line. The state of one server's line is a
:class:`QueueState`: the holder and the waiting entries. The adapter keeps it
in a file under the quodeq data dir and applies these transitions under a
file lock, so every process on the machine sees the same line.

Order of the line (first is next):

1. An exclusive run is a barrier: everything that queued before it goes
   first, it goes next, and everything that queued after it waits until it
   ends. That is the "nobody holds or waits" rule for experiments.
2. Between barriers, a manual run goes before an automated one.
3. Within a class, first come first served (``seq``, a counter the line hands
   out, so the clock plays no part).

A run that steps aside to let a manual run go first keeps its ``seq``, so it
does not lose its place among the automated runs.

Clients that are not quodeq (an open ``ollama run``, another app) are
outside the line; nothing here can see them.
"""
from __future__ import annotations

import enum
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any


class QueueClass(enum.StrEnum):
    """Who asked for the run. A manual run never steps aside; an automated one does."""

    MANUAL = "manual"
    AUTOMATED = "automated"


_CLASS_RANK = {QueueClass.MANUAL: 0, QueueClass.AUTOMATED: 1}


@dataclass(frozen=True, slots=True)
class QueueEntry:
    """One run in the line: which process, what class, and its place (``seq``)."""

    token: str
    pid: int
    queue_class: QueueClass
    exclusive: bool
    seq: int
    enqueued_at: str
    label: str = ""


@dataclass(frozen=True, slots=True)
class QueueHolder:
    """The run using the server, and the runs that waited behind it."""

    entry: QueueEntry
    acquired_at: str
    waited_behind: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class QueueState:
    """One server's line."""

    holder: QueueHolder | None = None
    waiting: tuple[QueueEntry, ...] = ()
    next_seq: int = 0


@dataclass(frozen=True, slots=True)
class QueueRequest:
    """What a run asks the line for. ``seq`` is set when a run that stepped aside comes back."""

    token: str
    pid: int
    queue_class: QueueClass = QueueClass.MANUAL
    exclusive: bool = False
    label: str = ""
    seq: int | None = None


def _order_key(entry: QueueEntry, barriers: Iterable[int]) -> tuple[int, int, int, int]:
    """Sort key of *entry*: exclusive barriers first, then class, then arrival."""
    epoch = sum(1 for b in barriers if b < entry.seq)
    return (epoch, int(entry.exclusive), _CLASS_RANK[entry.queue_class], entry.seq)


def _ordered(entries: Iterable[QueueEntry]) -> list[QueueEntry]:
    entries = list(entries)
    barriers = [e.seq for e in entries if e.exclusive]
    return sorted(entries, key=lambda e: _order_key(e, barriers))


def ordered_waiting(state: QueueState) -> list[QueueEntry]:
    """The waiting entries, next first."""
    return _ordered(state.waiting)


def next_in_line(state: QueueState) -> QueueEntry | None:
    """The entry that takes the server when it frees up, or None when nobody waits."""
    line = ordered_waiting(state)
    return line[0] if line else None


def _note_waiters(state: QueueState) -> QueueState:
    """Add whoever waits now to the holder's ``waited_behind``."""
    holder = state.holder
    if holder is None or not state.waiting:
        return state
    seen = set(holder.waited_behind)
    new = tuple(e.token for e in state.waiting if e.token not in seen)
    if not new:
        return state
    return replace(state, holder=replace(holder, waited_behind=holder.waited_behind + new))


def enqueue(state: QueueState, request: QueueRequest, now_iso: str) -> QueueState:
    """*state* with *request* in the line (unchanged when it is already there or holds)."""
    if (state.holder is not None and state.holder.entry.token == request.token) or any(
        e.token == request.token for e in state.waiting
    ):
        return _note_waiters(state)
    seq = state.next_seq if request.seq is None else request.seq
    entry = QueueEntry(
        token=request.token, pid=request.pid, queue_class=request.queue_class,
        exclusive=request.exclusive, seq=seq, enqueued_at=now_iso, label=request.label,
    )
    next_seq = max(state.next_seq, seq + 1)
    return _note_waiters(replace(state, waiting=state.waiting + (entry,), next_seq=next_seq))


def try_acquire(state: QueueState, token: str, now_iso: str) -> QueueState | None:
    """*state* with *token* holding the server, or None when it is not its turn yet."""
    if state.holder is not None:
        return None
    first = next_in_line(state)
    if first is None or first.token != token:
        return None
    rest = tuple(e for e in state.waiting if e.token != token)
    holder = QueueHolder(entry=first, acquired_at=now_iso)
    return _note_waiters(replace(state, holder=holder, waiting=rest))


def release(state: QueueState, token: str) -> QueueState:
    """*state* without *token*, as holder or waiter."""
    holder = state.holder
    if holder is not None and holder.entry.token == token:
        holder = None
    waiting = tuple(e for e in state.waiting if e.token != token)
    return replace(state, holder=holder, waiting=waiting)


def step_aside(state: QueueState, token: str, now_iso: str) -> QueueState:
    """*state* with holder *token* back in the line at its old place (same ``seq``)."""
    holder = state.holder
    if holder is None or holder.entry.token != token:
        return state
    entry = replace(holder.entry, enqueued_at=now_iso)
    return _note_waiters(replace(state, holder=None, waiting=state.waiting + (entry,)))


def drop_dead(state: QueueState, alive: Callable[[int], bool]) -> QueueState:
    """*state* without the entries whose process is gone (a crash, a kill)."""
    holder = state.holder
    if holder is not None and not alive(holder.entry.pid):
        holder = None
    waiting = tuple(e for e in state.waiting if alive(e.pid))
    if holder is state.holder and len(waiting) == len(state.waiting):
        return state
    return replace(state, holder=holder, waiting=waiting)


def should_yield(state: QueueState, token: str) -> bool:
    """True when *token* holds the server and must step aside for someone ahead of it.

    Only an automated, non-exclusive holder ever steps aside, and only for a
    waiter that the line puts before it: a manual run in the same stretch
    between exclusive barriers. An automated run that queued later never
    pushes it out, and nothing pushes out a manual or exclusive run.
    """
    holder = state.holder
    if holder is None or holder.entry.token != token:
        return False
    entry = holder.entry
    if entry.queue_class != QueueClass.AUTOMATED or entry.exclusive or not state.waiting:
        return False
    return _ordered(state.waiting + (entry,))[0].token != token


def waited_behind_count(state: QueueState, token: str) -> int:
    """How many other runs waited while *token* held the server."""
    holder = state.holder
    if holder is None or holder.entry.token != token:
        return 0
    return len(holder.waited_behind)


def describe_wait(state: QueueState, token: str) -> str:
    """One line for the log: who holds the server and how many are ahead of *token*."""
    parts = []
    if state.holder is not None:
        h = state.holder.entry
        kind = f"{h.queue_class}, exclusive" if h.exclusive else str(h.queue_class)
        label = f" {h.label}" if h.label else ""
        parts.append(f"in use by pid {h.pid}{label} ({kind}) since {state.holder.acquired_at}")
    line = ordered_waiting(state)
    ahead = next((i for i, e in enumerate(line) if e.token == token), len(line))
    if ahead:
        parts.append(f"{ahead} run(s) ahead in line")
    return "; ".join(parts) or "free"


# ---------------------------------------------------------------------------
# File form
# ---------------------------------------------------------------------------

def _entry_to_dict(e: QueueEntry) -> dict[str, Any]:
    return {
        "token": e.token, "pid": e.pid, "class": str(e.queue_class), "exclusive": e.exclusive,
        "seq": e.seq, "enqueued_at": e.enqueued_at, "label": e.label,
    }


def _entry_from_dict(d: Any) -> QueueEntry | None:
    if not isinstance(d, Mapping):
        return None
    try:
        return QueueEntry(
            token=str(d["token"]), pid=int(d["pid"]), queue_class=QueueClass(d["class"]),
            exclusive=bool(d.get("exclusive", False)), seq=int(d["seq"]),
            enqueued_at=str(d.get("enqueued_at", "")), label=str(d.get("label", "")),
        )
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def state_to_dict(state: QueueState) -> dict[str, Any]:
    """The JSON form of *state*."""
    holder = None
    if state.holder is not None:
        holder = {
            **_entry_to_dict(state.holder.entry),
            "acquired_at": state.holder.acquired_at,
            "waited_behind": list(state.holder.waited_behind),
        }
    return {
        "holder": holder,
        "waiting": [_entry_to_dict(e) for e in state.waiting],
        "next_seq": state.next_seq,
    }


def state_from_dict(data: Any) -> QueueState:
    """*data* read back; anything unreadable is dropped, so a damaged file means an empty line."""
    if not isinstance(data, Mapping):
        return QueueState()
    holder = None
    raw_holder = data.get("holder")
    entry = _entry_from_dict(raw_holder)
    if entry is not None and isinstance(raw_holder, Mapping):
        behind = raw_holder.get("waited_behind")
        holder = QueueHolder(
            entry=entry, acquired_at=str(raw_holder.get("acquired_at", "")),
            waited_behind=tuple(str(t) for t in behind) if isinstance(behind, list) else (),
        )
    raw_waiting = data.get("waiting")
    waiting = tuple(
        e for e in (_entry_from_dict(d) for d in (raw_waiting if isinstance(raw_waiting, list) else []))
        if e is not None
    )
    seqs = [e.seq for e in waiting] + ([holder.entry.seq] if holder else [])
    try:
        next_seq = int(data.get("next_seq", 0))
    except (TypeError, ValueError, OverflowError):
        next_seq = 0
    return QueueState(holder=holder, waiting=waiting, next_seq=max([next_seq, *(s + 1 for s in seqs)]))
