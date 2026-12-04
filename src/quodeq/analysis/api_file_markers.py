"""The ``file_done`` markers the API runner writes for the files of one model call.

Clean end-to-end call: ``ok``. Lossy call (the server was not reached, it
failed, or the answer was cut): ``error``. The ``error`` status is left out
of the cache's ok files (the next run sends them again), and the
failure-streak breaker and the post-run reachability guard count it.

A call whose server was not reached or did not answer (``api_call_evidence``'s
``no_answer``) also gets the machine-readable cause ``no_answer``, beside the
human reason. A run that stops only on a dead server (``cache.failure_breaker``)
counts those markers and nothing else.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from quodeq.analysis.errors import FatalProviderError
from quodeq.core.evidence.markers import FileDoneCause, FileDoneStatus

if TYPE_CHECKING:
    from quodeq.analysis._api_response import CallOutcome
    from quodeq.analysis.mcp.router import FindingsRouter

_LOSSY_REASON = "model call failed (unreachable or errored)"
_NO_ANSWER_REASON = "model server did not answer (unreachable, timed out or a server error)"


def mark_source_files_done(
    router: FindingsRouter, source_file_paths: list[str] | None,
    outcome: CallOutcome, fatal_exc: FatalProviderError | None,
) -> None:
    """Mark every file of the call done: ``ok`` on a clean call, ``error`` on a lossy one."""
    if not source_file_paths:
        return
    status = FileDoneStatus.ERROR if outcome.was_lossy else FileDoneStatus.OK
    reason = cause = None
    if fatal_exc is not None:
        reason = f"fatal provider error ({fatal_exc.reason}): {fatal_exc}"
    elif outcome.was_lossy:
        no_answer = bool((outcome.error or {}).get("no_answer"))
        reason = _NO_ANSWER_REASON if no_answer else _LOSSY_REASON
        cause = FileDoneCause.NO_ANSWER if no_answer else None
    for path in source_file_paths:
        router.mark_file_done(file=path, status=status, reason=reason, cause=cause)
