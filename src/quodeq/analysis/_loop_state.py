"""Dim-state I/O and process-level guards shared by the dimension loops."""
from __future__ import annotations

import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from quodeq.analysis.run_types import RunConfig
from quodeq.analysis.errors import (
    REASON_AGENT_FAILURE_STREAK, REASON_CANCELLED_SIGNAL, REASON_CIRCUIT_BREAKER,
    REASON_FAILED_EXCEPTION, REASON_PROVIDER_FATAL,
    FatalProviderError, provider_exit_reason,
)
from quodeq.core.observability import NULL_LOG, LogSink
from quodeq.shared import cancellation
from quodeq.core.run.coverage import Coverage
from quodeq.core.run.dimensions import DimState, IllegalDimTransitionError
from quodeq.data.fs.dimensions_state_store import write_dim_state


@dataclass(frozen=True, slots=True)
class DimTransition:
    """Target dim state plus the reason fields ``write_dim_state`` records.

    ``reason`` explains an INCOMPLETE transition; ``exit_reason`` qualifies a
    DONE one. Both are optional and never used together. ``coverage`` goes
    with a DONE one: the files the dimension read, failed and never reached.
    """

    state: DimState
    reason: str | None = None
    exit_reason: str | None = None
    coverage: Coverage | None = None


def safe_write_dim_state(
    run_dir: Path | None, dim: str, transition: DimTransition, *, log: LogSink = NULL_LOG,
    write_state: Callable[..., None] | None = None,
) -> None:
    """Best-effort dim-state write. Never raises into the loop.

    Tests that mock RunConfig don't have a real work_dir, and we don't
    want state I/O failures to crash the loop. Logged at WARNING for
    visibility. Lifecycle errors (illegal transition) are also swallowed:
    if the state machine rejects the transition, that's a bug we want to
    see in logs but not crash on. *write_state* defaults to the data-layer
    ``write_dim_state`` (tests pass a fake).
    """
    if run_dir is None:
        return
    try:
        run_dir = Path(run_dir)
    except (TypeError, ValueError):
        return
    writer = write_state if write_state is not None else write_dim_state
    try:
        writer(
            run_dir, dim, transition.state,
            reason=transition.reason, exit_reason=transition.exit_reason,
            coverage=transition.coverage,
        )
    except IllegalDimTransitionError as exc:
        log.warning(f"[loop] dim-state transition rejected: {exc}")
    except (OSError, AttributeError, TypeError) as exc:
        log.warning(f"[loop] dim-state write failed for {dim}: {exc}")


def run_dir_for(config: RunConfig) -> Path | None:
    """Resolve the run directory for ``dimensions.json`` writes.

    Returns ``config.run_dir`` when set -- the canonical anchor populated by
    the CLI/API entry point. The lifecycle context seeds ``dimensions.json``
    at this same path, so loop transitions and lifecycle seed agree.

    Falls back to ``work_dir`` / ``src`` for tests and any caller that
    hasn't been migrated to populate ``run_dir``. Backward-compat: in pre-
    fix code paths, ``work_dir`` was the evidence subdir, which caused the
    loop to write a parallel ``dimensions.json`` the API never read. New
    callers should always populate ``run_dir`` explicitly.

    Only accepts a real ``Path`` or ``str``. Mocked configs (whose fields
    are ``MagicMock`` instances) return ``None`` so tests don't create
    stray ``<MagicMock id=...>`` directories in the CWD.
    """
    for attr in ("run_dir", "work_dir", "src"):
        candidate = getattr(config, attr, None)
        if isinstance(candidate, (str, Path)):
            try:
                return Path(candidate)
            except (TypeError, ValueError):
                continue
    return None


def interruption_reason(exc: BaseException | None = None) -> str:
    """Map a process state and optional exception to a dim-state reason.

    - Fatal provider error (quota/auth/billing): 'provider_fatal'.
    - Circuit-breaker trip: returns 'circuit_breaker' (recognised so the
      lifecycle exit handler can map to exit_reason=failure_streak).
    - Cancellation flag set: the recorded cancel cause ('provider_fatal',
      'agent_failure_streak') when there is one, else 'cancelled_signal'.
    - Otherwise: 'failed_exception'.
    """
    from quodeq.analysis.cache.failure_streak import CircuitBreakerError
    if isinstance(exc, FatalProviderError):
        return provider_exit_reason(exc.reason)
    if isinstance(exc, CircuitBreakerError):
        return REASON_CIRCUIT_BREAKER
    if cancellation.is_cancelled():
        reason = cancellation.cancel_reason() or ""
        if reason.startswith(REASON_PROVIDER_FATAL):
            return provider_exit_reason(reason)
        if reason == REASON_AGENT_FAILURE_STREAK:
            return REASON_AGENT_FAILURE_STREAK
        return REASON_CANCELLED_SIGNAL
    return REASON_FAILED_EXCEPTION


def silence_broken_stdout() -> None:
    """Redirect stdout/stderr to /dev/null after a BrokenPipeError.

    Once the parent has closed its end of the pipe every subsequent write to
    stdout/stderr raises BrokenPipeError. The actual analysis work (evidence
    files, MCP calls, etc.) doesn't depend on those streams - only logging
    does. Swapping the streams to /dev/null lets remaining dimensions run.
    """
    try:
        devnull = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115 - long-lived
    except OSError:
        # /dev/null itself could not be opened, so the streams stay broken and
        # there is no channel left to report on. Callers proceed; later writes
        # keep raising BrokenPipeError, which the loop already treats as
        # non-fatal.
        return
    sys.stdout = devnull
    sys.stderr = devnull
