"""API runner for direct LLM evaluation.

Calls LLM APIs directly via the raw OpenAI client and writes findings as
JSONL evidence -- the same format the CLI runner produces via MCP.

The model's reply is parsed with the lenient short-key schema in
``_api_schema``; the findings router enriches each one before it is written.

Requires the ``quodeq[api]`` extra: ``pip install 'quodeq[api]'``
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from quodeq.analysis._api_call import ApiRunnerConfig, call_api
from quodeq.analysis.api_call_evidence import failed_call
from quodeq.analysis._api_response import CallOutcome
from quodeq.analysis._api_enrichment import (
    derive_run_paths,
    infer_end_line,
    resolve_file_paths,
)
from quodeq.analysis.errors import FatalProviderError
from quodeq.analysis.file_call_log import record_model_call
from quodeq.analysis.mcp.precedent_signals import precedent_signals
from quodeq.analysis.mcp.router import CompiledContext, FindingsRouter
from quodeq.analysis.mcp.schemas import FileDoneStatus
from quodeq.analysis.mcp.finding_admission import run_catalog
from quodeq.analysis.server_turn import in_server_turn
from quodeq.context.project_shape import detect_shape
from quodeq.context.trust_model import resolve_trust_model
from quodeq.data.fs.standards_loader import load_compiled_refs, load_compiled_requirements
from quodeq.shared.log_sink import LoggerSink

if TYPE_CHECKING:
    from quodeq.analysis.run_types import RunConfig
    from quodeq.data.events.writer import EventLogWriter

_log = logging.getLogger(__name__)


def _repo_signals(work_dir: Path | None) -> dict[str, object]:
    """The shape/trust facts the router reads off the repo under evaluation."""
    if work_dir is None:
        return {"project_shape": None, "trust_model": None}
    return {"project_shape": detect_shape(work_dir), "trust_model": resolve_trust_model(work_dir)}


def _build_router_context(
    compiled_dir: Path | None,
    dimension: str | None,
    work_dir: Path | None,
    project_dir: Path | None,
    run_dir: Path | None,
) -> CompiledContext | None:
    """Build the CompiledContext that FindingsRouter needs for enrichment.

    Returns ``None`` when *compiled_dir* is unset, signalling that the
    caller should write findings without enrichment (legacy behaviour).

    *run_dir* locates the run directory holding the semantic precedent
    corpus's circuit-breaker marker (see ``load_precedent_corpus``).
    """
    if not compiled_dir:
        return None
    try:
        return CompiledContext(
            catalog=run_catalog(compiled_dir, [dimension] if dimension else []),
            compiled_refs=load_compiled_refs(compiled_dir, dimension) or {},
            compiled_reqs=load_compiled_requirements(compiled_dir, dimension) or {},
            dimension=dimension,
            work_dir=work_dir,
            **_repo_signals(work_dir),
            **precedent_signals(project_dir, run_dir, log=LoggerSink(_log)),
        )
    except (OSError, json.JSONDecodeError) as exc:
        _log.warning("Could not build enrichment context: %s -- writing raw", exc)
        return None


def _build_event_log(run_dir: Path):
    """EventLogWriter on the run's ``events.jsonl``.

    Lazy import: ``quodeq.data.events`` stays off the import path for
    callers that never reach the write phase.
    """
    from quodeq.data.events.writer import EventLogWriter  # noqa: PLC0415
    return EventLogWriter(run_dir / "events.jsonl")


def _build_cache_writer(
    run_config: RunConfig | None, dim_id: str | None,
) -> Callable | None:
    """The ``on_file_done`` cache-writer closure, or None to skip caching.

    Both *run_config* and *dim_id* are required for the synchronous
    cache-write path; legacy callers that omit either get None (no cache is
    written). Imports stay lazy so the cache machinery loads only when the
    path is actually enabled.

    When ``classify_files_via_cache`` has already stashed this dimension's
    ClassifyResult (read back via ``RunConfig.classify_cache``), its
    ``miss_hashes`` is passed through so the writer reuses the hash classify
    already computed instead of re-hashing every dispatched file, together
    with its ``miss_stamps`` so the writer can tell a stale hash from a
    current one.
    """
    if run_config is None or dim_id is None:
        return None
    from quodeq.analysis.cache.cache_writer import (  # noqa: PLC0415
        CacheWriterSpec,
        build_cache_writer,
    )
    from quodeq.analysis.cache.local import default_cache_root as _dcr  # noqa: PLC0415
    content_hashes = content_stamps = None
    stashed = run_config.classify_cache(dim_id)
    if stashed is not None:
        content_hashes = stashed.result.miss_hashes
        content_stamps = stashed.result.miss_stamps
    return build_cache_writer(
        CacheWriterSpec.from_run_config(
            run_config, dim_id, _dcr(), content_hashes, content_stamps,
        ),
    )


def _resolve_run_collaborators(
    jsonl_file: Path,
    run_config: RunConfig | None,
    dim_id: str | None,
    event_log: EventLogWriter | None,
    cache_writer: Callable | None,
) -> tuple[EventLogWriter, Callable | None]:
    """Ensure the evidence dir exists, and resolve the event-log/cache-writer
    defaults for the ones the caller left unset."""
    jsonl_file.parent.mkdir(parents=True, exist_ok=True)
    if event_log is None:
        event_log = _build_event_log(jsonl_file.parent.parent)
    if cache_writer is None:
        cache_writer = _build_cache_writer(run_config, dim_id)
    return event_log, cache_writer


def _mark_source_files_done(
    router: FindingsRouter,
    source_file_paths: list[str] | None,
    was_lossy: bool,
    fatal_exc: FatalProviderError | None,
) -> None:
    """Mark every source file done: 'ok' on a clean call, 'error' on a lossy one.

    Clean end-to-end call -> 'ok'; lossy call (model unreachable / network /
    timeout) -> 'error'. The 'error' status is excluded from the cache's
    ok_files set (files still re-dispatch next run), but lets the
    failure-streak breaker and the post-run reachability guard see the
    failure and fail the run loudly.
    """
    if not source_file_paths:
        return
    status = FileDoneStatus.ERROR if was_lossy else FileDoneStatus.OK
    reason = None
    if fatal_exc is not None:
        reason = f"fatal provider error ({fatal_exc.reason}): {fatal_exc}"
    elif was_lossy:
        reason = "model call failed (unreachable or errored)"
    for path in source_file_paths:
        router.mark_file_done(file=path, status=status, reason=reason)


@dataclass(frozen=True)
class ApiAnalysisRequest:
    """Per-call inputs to ``run_api_analysis``: the prompt, its evidence sink,
    and the enrichment/cache-key context.

    ``dim_id`` and ``dimension`` stay separate fields even though the one
    production caller (``subprocess.py``) always passes ``cfg.dimension`` to
    both -- tests exercise them independently (``dim_id`` keys the cache
    write, ``dimension`` selects compiled standards for enrichment).
    """

    prompt: str
    jsonl_file: Path
    compiled_dir: Path | None = None
    dimension: str | None = None
    work_dir: Path | None = None
    source_file_paths: list[str] | None = None
    run_config: RunConfig | None = None
    dim_id: str | None = None
    defer_truncated: bool = False
    """Set by a caller that will send the files again (in smaller batches,
    or with thinking allowed). A truncated answer then writes nothing and
    is left to that caller."""


@dataclass(frozen=True)
class ApiRunnerSeams:
    """Test-injection seams for ``run_api_analysis``: event log, cache
    writer, and the ``FindingsRouter`` factory. ``cache_writer=None`` keeps
    meaning "no cache" (``_resolve_run_collaborators`` checks it via ``is None``).
    """

    event_log: EventLogWriter | None = None
    cache_writer: Callable | None = None
    router_factory: Callable[..., FindingsRouter] = FindingsRouter


def _call_model(
    request: ApiAnalysisRequest, config: ApiRunnerConfig,
) -> tuple[CallOutcome, FatalProviderError | None]:
    """Call the model; a fatal provider error (quota/auth/billing) is captured
    rather than raised -- the caller still needs to write 'error' markers
    first (the breaker and reachability guard rely on them) before re-raising it.
    """
    start = time.monotonic()
    try:
        return in_server_turn(call_api, request.prompt, config), None  # may step aside first
    except FatalProviderError as exc:
        return failed_call(exc, start), exc


def _enrich(
    request: ApiAnalysisRequest, findings: list[dict],
) -> tuple[list[dict], CompiledContext | None]:
    """Resolve/enrich the call's findings and build the router context."""
    if request.source_file_paths:
        findings = resolve_file_paths(findings, request.source_file_paths, log=LoggerSink(_log))
    infer_end_line(findings)

    project_dir, run_dir = derive_run_paths(request.jsonl_file)
    ctx = _build_router_context(
        request.compiled_dir, request.dimension, request.work_dir, project_dir, run_dir,
    )
    return findings, ctx


def run_api_analysis(
    *,
    request: ApiAnalysisRequest,
    config: ApiRunnerConfig,
    seams: ApiRunnerSeams = ApiRunnerSeams(),
) -> bool:
    """Call the LLM and write findings as JSONL evidence through ``FindingsRouter``.

    Returns True when the answer was truncated by the output budget. With
    ``request.defer_truncated`` nothing is written in that case and the
    caller sends the files again; otherwise they get error markers.

    Both the CLI/MCP and API paths write per-dim evidence through this one
    sink, which owns atomic writes, dedup/enrichment, and the
    ``mark_file_done`` marker the V2 cache's ``ok_files`` filter reads. See
    ``_mark_source_files_done`` for the marker contract and
    ``_call_model`` for the fatal-provider-error capture.

    ``request.run_config``/``request.dim_id`` enable the cache-write path via
    ``FindingsRouter(on_file_done=...)``. ``seams`` groups the three test
    injection points -- see ``ApiRunnerSeams`` for the ``cache_writer=None``
    contract.
    """
    outcome, fatal_exc = _call_model(request, config)
    if outcome.truncated and request.defer_truncated:
        record_model_call(request, config, outcome, fatal_exc, written=None)
        return True
    written = None
    try:
        written = _write_findings(request, outcome, fatal_exc, seams)
    finally:  # logged after routing, so the line counts what routing dropped too
        record_model_call(request, config, outcome, fatal_exc, written=written)
    if fatal_exc is not None:
        raise fatal_exc
    return outcome.truncated


def _write_findings(
    request: ApiAnalysisRequest, outcome: CallOutcome, fatal_exc: FatalProviderError | None, seams: ApiRunnerSeams,
) -> int | None:
    """Route the call's findings into the evidence, mark its files done; how many were written."""
    was_lossy = outcome.was_lossy
    findings, ctx = _enrich(request, outcome.findings)
    _log.debug(
        "API runner: %d findings, lossy=%s, marking %d file(s) as %s",
        len(findings), was_lossy,
        len(request.source_file_paths) if request.source_file_paths else 0,
        "error" if was_lossy else "ok",
    )
    event_log, cache_writer = _resolve_run_collaborators(
        request.jsonl_file, request.run_config, request.dim_id,
        seams.event_log, seams.cache_writer,
    )
    with open(request.jsonl_file, "a", encoding="utf-8") as fh:
        router = seams.router_factory(
            fh, context=ctx, event_log=event_log, on_file_done=cache_writer,
        )
        routed = router.receive_many(findings)
        _mark_source_files_done(router, request.source_file_paths, was_lossy, fatal_exc)
    return len(routed) if isinstance(routed, list) else None
