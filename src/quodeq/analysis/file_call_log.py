"""Log each model call of the API runner for the run's per-file records.

One line per call in ``<run_dir>/file_records/<dim>.calls.jsonl``: the files
the call carried, how it ended (ok, error, or deferred when a cut answer is
sent again in smaller pieces), finish reason, time, tokens and the
reasoning effort it went out with. ``core/run/file_outcomes`` folds the log
into one record per file when the dimension ends.

A failed call keeps its time, any tokens the error reported and
``error``: the exception class, whether it was a timeout and a read
timeout, and the HTTP status. ``drops`` counts what became of the
answer's findings (``core/run/call_drops``).
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

from quodeq.core.run.call_drops import call_drops
from quodeq.core.run.file_outcomes import token_counts
from quodeq.data.fs.file_records_store import append_call

if TYPE_CHECKING:
    from quodeq.analysis._api_response import CallOutcome
    from quodeq.analysis._api_call import ApiRunnerConfig
    from quodeq.analysis._api_runner import ApiAnalysisRequest
    from quodeq.analysis.errors import FatalProviderError

CALL_OK = "ok"
CALL_ERROR = "error"
CALL_DEFERRED = "deferred"


def record_model_call(
    request: ApiAnalysisRequest, config: ApiRunnerConfig, outcome: CallOutcome,
    fatal_exc: FatalProviderError | None = None, *, written: int | None = None,
) -> None:
    """Append one call to the log; a call outside a run (no run dir) is not logged.

    *written* is how many of the answer's findings routing wrote (None when
    the answer was not written), so the line can count routing's drops.
    """
    run_dir = getattr(request.run_config, "run_dir", None)
    dimension = request.dim_id or request.dimension
    if run_dir is None or not dimension or not request.source_file_paths:
        return
    if outcome.truncated and request.defer_truncated:
        status = CALL_DEFERRED
    else:
        status = CALL_ERROR if outcome.was_lossy else CALL_OK
    files = list(request.source_file_paths)
    append_call(run_dir, dimension, {
        "files": files,
        "status": status,
        "truncated": outcome.truncated,
        "finish_reason": outcome.finish_reason,
        "duration_s": outcome.duration_s,
        "usage": dict(outcome.usage) if isinstance(outcome.usage, Mapping) else token_counts(outcome.usage),
        "model": config.model,
        "reasoning_effort": config.reasoning_effort,
        "fatal": getattr(fatal_exc, "reason", None),
        "error": dict(outcome.error) if outcome.error else None,
        "drops": call_drops(
            outcome.drops, written=written, files=files, findings=outcome.findings,
        ),
    })
