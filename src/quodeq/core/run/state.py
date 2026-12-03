"""Run lifecycle state machine (pure; persistence in data/fs/run_status_store).

CONTEXT.md defines **Run** as a first-class domain concept; the states and
allowed transitions below are its invariants and belong to core. Reading and
writing ``status.json`` lives in ``data/fs/run_status_store.py``.
"""
from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import Any

from quodeq.core.run.coverage import Coverage
from quodeq.core.run.origin import RunOrigin
from quodeq.core.run.queue_wait import QueueWait

SCHEMA_VERSION = 2
STATUS_FILENAME = "status.json"


class RunState(enum.StrEnum):
    """The states a run passes through, as persisted in ``status.json``.

    String-valued because the value is the on-disk representation; renaming a
    member breaks every status file already written. StrEnum (not a bare
    ``(str, enum.Enum)`` mixin) so ``str()``/f-strings/``%s`` render the
    plain value ("done") instead of "RunState.DONE" -- equality, hashing and
    json.dumps were already value-based either way.
    """

    PENDING = "pending"
    RUNNING = "running"
    FINALIZING = "finalizing"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class RunStatus:
    """The full set of fields ``status.json`` can carry for one run.

    Passed to ``run_status_store.write_status`` instead of 13 separate
    keyword arguments; ``_build_status_payload`` maps this 1:1 onto the
    wire format (see that module for the exact key set and defaulting
    rules, which are unchanged by this type).
    """

    state: RunState
    job_id: str
    started_at: str
    dimensions: list[str]
    phase: str | None = None
    current_dimension: str | None = None
    pid: int | None = None
    exit_reason: str | None = None
    finalized_at: str | None = None
    deadline_at: str | None = None
    ai_provider: str | None = None
    ai_model: str | None = None
    time_limit_s: int | None = None
    commit_sha: str | None = None
    # True when the working tree had uncommitted tracked changes at run start,
    # so two runs on one commit may still have evaluated different code.
    commit_dirty: bool | None = None
    # Where the run came from (a CI workflow or the CLI), recorded at start.
    origin: RunOrigin | None = None
    # The grade formula version (GRADE_ALGO_VERSION) the run was scanned with;
    # None on a run written before the field existed.
    grade_algo_version: int | None = None
    # Files the run analysed, failed and never reached, summed over its
    # dimensions; written with the terminal state, None before that.
    coverage: Coverage | None = None
    # Why a ``done`` run left files unread (core/run/completeness.py
    # IncompleteReason value), None when it read every file. A done run with
    # a reason reads as incomplete; the state on disk stays ``done`` so any
    # build, old or new, treats it as a finished run.
    incomplete_reason: str | None = None
    # Where the run waits for the model server (core/run/queue_wait.py);
    # None while it holds the server or was never queued. Written only on a
    # state that is not terminal.
    queue_wait: QueueWait | None = None

    @classmethod
    def from_status_dict(cls, d: dict[str, Any]) -> "RunStatus":
        """Rebuild a ``RunStatus`` from ``read_status()`` output (or a compatible dict)."""
        return cls(
            state=RunState(d["state"]),
            job_id=d.get("job_id", ""),
            started_at=d.get("started_at", ""),
            dimensions=d.get("dimensions") or [],
            phase=d.get("phase"),
            current_dimension=d.get("current_dimension"),
            pid=d.get("pid"),
            exit_reason=d.get("exit_reason"),
            finalized_at=d.get("finalized_at"),
            deadline_at=d.get("deadline_at"),
            ai_provider=d.get("ai_provider"),
            ai_model=d.get("ai_model"),
            time_limit_s=d.get("time_limit_s"),
            commit_sha=d.get("commit_sha"),
            commit_dirty=d.get("commit_dirty"),
            origin=RunOrigin.from_dict(d.get("origin")),
            grade_algo_version=d.get("grade_algo_version"),
            coverage=Coverage.from_dict(d.get("coverage")),
            incomplete_reason=d.get("incomplete_reason"),
        )


TERMINAL_STATES: frozenset[RunState] = frozenset({RunState.DONE, RunState.FAILED, RunState.CANCELLED})

ACTIVE_STATES: frozenset[RunState] = frozenset({RunState.PENDING, RunState.RUNNING, RunState.FINALIZING})

# Spellings older builds wrote to status.json / index rows, or that the
# derived run-list vocabulary used before it was folded into RunState
# (2026-09-22). Reading is the only place they are allowed to appear.
_LEGACY_SPELLINGS: dict[str, RunState] = {
    "complete": RunState.DONE, "completed": RunState.DONE, "finished": RunState.DONE,
    "in_progress": RunState.RUNNING,
    "canceled": RunState.CANCELLED,
    "error": RunState.FAILED, "lost": RunState.FAILED,
}


_BY_SPELLING: dict[str, RunState] = {m.value: m for m in RunState} | _LEGACY_SPELLINGS


def parse_run_state(raw: str | None) -> RunState:
    """The ``RunState`` a stored or transmitted state string means.

    Accepts every member value plus the legacy spellings above, case- and
    whitespace-insensitive. Raises ``ValueError`` for anything else so a
    corrupt status file is reported, not silently mapped.
    """
    state = _BY_SPELLING.get((raw or "").strip().lower())
    if state is None:
        raise ValueError(f"unknown run state: {raw!r}")
    return state


# Allowed transitions (src -> set of dst). All other transitions raise.
_ALLOWED_TRANSITIONS: dict[RunState, frozenset[RunState]] = {
    RunState.PENDING: frozenset({RunState.RUNNING, RunState.CANCELLED, RunState.FAILED}),
    RunState.RUNNING: frozenset({RunState.FINALIZING, RunState.CANCELLED, RunState.FAILED}),
    RunState.FINALIZING: frozenset({RunState.DONE, RunState.CANCELLED, RunState.FAILED}),
    # Terminal states accept no further transitions.
    RunState.DONE: frozenset(),
    RunState.FAILED: frozenset(),
    RunState.CANCELLED: frozenset(),
}


class IllegalTransitionError(RuntimeError):
    """Raised when a state transition is not permitted by the state machine."""


class UnsupportedSchemaError(RuntimeError):
    """Raised when status.json has a schema_version newer than this code supports."""


def validate_transition(src: RunState, dst: RunState) -> None:
    """Raise IllegalTransitionError if *src → dst* is not permitted."""
    allowed = _ALLOWED_TRANSITIONS.get(src, frozenset())
    if dst not in allowed:
        raise IllegalTransitionError(f"{src.value} → {dst.value} is not a permitted transition")
