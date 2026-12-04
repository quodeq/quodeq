"""FindingsRouter: deduplicates and writes findings to JSONL.

Transformation (enrichment, downweights) is delegated to FindingEnricher.
"""
from __future__ import annotations

import io
import json
import logging
import sys
from pathlib import Path
from typing import Callable, Protocol, runtime_checkable

from quodeq.shared.constants import PLATFORM_WIN32

if sys.platform != PLATFORM_WIN32:
    import fcntl

from quodeq.analysis.mcp.enricher import (
    CompiledContext,
    FileReader,
    FindingEnricher,
)
from quodeq.analysis.mcp.finding_admission import ADMISSION_KEY, ADMISSION_UNMAPPED, unmapped_feedback
from quodeq.analysis.mcp.receipt import Receipt, ReceiptStatus
from quodeq.analysis.mcp.schemas import JSONL_MARKER_FILE_DONE, FileDoneStatus
from quodeq.core.evidence.markers import MARKER_CAUSE_KEY
from quodeq.shared.log_sink import SHARED_LOG
from typing import TYPE_CHECKING, TextIO

if TYPE_CHECKING:
    from quodeq.data.events.writer import EventLogWriter

_logger = logging.getLogger(__name__)


@runtime_checkable
class DeduplicationStore(Protocol):
    """Abstraction for finding deduplication state.

    The default implementation uses a process-local ``set``.  For horizontal
    scaling (multiple MCP server instances), implement this protocol with a
    shared backend (e.g. Redis set) and pass it to ``FindingsRouter``.
    """

    def __contains__(self, key: tuple) -> bool: ...
    def add(self, key: tuple) -> None:
        """Record *key* as seen so the next finding with it is dropped."""
        ...


def _locked_write(fh: TextIO, line: str) -> None:
    """Write a line to *fh*, holding an exclusive POSIX lock when possible.

    The lock protects against concurrent writes from sibling MCP server
    processes that share the same JSONL output file.  Falls back to a plain
    write when the file handle doesn't support ``fileno()`` (e.g. StringIO
    in tests) or on Windows.
    """
    use_lock = sys.platform != PLATFORM_WIN32
    if use_lock:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX)
        except (OSError, io.UnsupportedOperation):
            use_lock = False
    try:
        fh.write(line)
        # Per-line flush is intentional: sibling MCP server processes share
        # the same JSONL output file.  Flushing while the exclusive lock is
        # held guarantees that data reaches disk before the lock is released,
        # preventing data loss on crash and partial-write interleaving.
        fh.flush()
    finally:
        if use_lock:
            fcntl.flock(fh, fcntl.LOCK_UN)


class FindingsRouter:
    """Canonical sink for per-dimension JSONL evidence.

    Every provider path that writes ``<dim>_evidence.jsonl`` MUST go through
    a router instance:

    - **CLI/MCP path:** the agent calls ``report_finding`` and ``mark_file_done``
      MCP tools; the dispatcher in ``mcp/handlers.py`` forwards each call to
      this router via ``receive`` / ``mark_file_done``.
    - **API path:** ``analysis/_api_runner.py`` opens the JSONL,
      constructs a router pointed at that file handle, and calls ``receive``
      per finding plus ``mark_file_done`` per source file on a clean return.
    - **Future paths:** any new provider integration uses this same surface.
      Adding a path that bypasses the router is a regression because the V2
      cache layer (``analysis/cache/dimension_helpers.py``) only persists
      files with a ``mark_file_done: ok`` marker -- without one, every run
      re-dispatches every file.

    Beyond the marker contract, the router owns:
    - Atomic per-line writes via ``_locked_write`` (concurrency-safe).
    - Dedup by (principle, file, line, type) -- skips duplicate findings.
    - Delegates all transformation to ``FindingEnricher``.
    - Returns feedback strings to the LLM for the ``Duplicate`` / ``Recorded``
      flow when called from the MCP handler.
    """

    def __init__(
        self,
        output_fh: TextIO,
        context: CompiledContext | None = None,
        file_reader: FileReader | None = None,
        event_log: "EventLogWriter | None" = None,
        on_file_done: "Callable[[str, list[dict]], None] | None" = None,
    ):
        self._fh = output_fh
        self._enricher = FindingEnricher(context or CompiledContext(), file_reader, log=SHARED_LOG)
        self._seen: DeduplicationStore = set()
        self._event_log: EventLogWriter | None = event_log
        self._on_file_done: "Callable[[str, list[dict]], None] | None" = on_file_done
        self._findings_by_file: dict[str, list[dict]] = {}
        # (file, line, reported req) refused once: the model gets one retry,
        # a second unknown code is recorded as unmapped.
        self._refused: set[tuple] = set()
        self.counter = 0

    def receive(self, args: dict) -> Receipt:
        """Process one finding the model reported and say what happened to it."""
        key = self._enricher.dedup_key(args)
        if key in self._seen:
            return Receipt("Duplicate finding, already captured. Move on.", ReceiptStatus.DUPLICATE)

        finding = self._enricher.enrich(args)
        unmapped = self._enricher.last_unmapped
        if unmapped is not None:
            attempt = (args.get("file"), args.get("line"), args.get("req"))
            if attempt not in self._refused:
                self._refused.add(attempt)
                return Receipt(unmapped_feedback(unmapped, args.get("req")), ReceiptStatus.REJECTED)
        self._seen.add(key)
        self._finish_finding(finding)
        if unmapped is not None and finding.get(ADMISSION_KEY) == ADMISSION_UNMAPPED:
            return Receipt(
                f"Recorded as unmapped: {args.get('req')!r} is not in the standard. Move on.",
                ReceiptStatus.UNMAPPED,
            )
        if unmapped is not None:
            return Receipt(
                f"Recorded under {finding.get('p')!r} without a valid requirement code. Move on.",
                ReceiptStatus.RECORDED,
            )
        return Receipt(f"Finding #{self.counter} recorded.", ReceiptStatus.RECORDED)

    def receive_many(self, findings: list[dict]) -> list[dict]:
        """Process a batch of findings (typically one file's), enriched with
        one precedent lookup instead of one embedding call per finding.

        Same dedup/write/event/counter contract as `receive`: a finding whose
        dedup key was already seen (including an earlier one in this same
        batch) is skipped. Returns the enriched dicts for every finding that
        was written, in order.
        """
        pending: list[dict] = []
        for args in findings:
            key = self._enricher.dedup_key(args)
            if key in self._seen:
                continue
            self._seen.add(key)
            pending.append(args)

        results = self._enricher.enrich_many(pending)
        for finding in results:
            self._finish_finding(finding)
        return results

    def _finish_finding(self, finding: dict) -> None:
        """Write, event-emit, and file-track one already-enriched finding."""
        line = json.dumps(finding) + "\n"
        _locked_write(self._fh, line)
        # An unmapped finding has no principle; it never reaches the event log,
        # so the grade tables can never score it under a blank one.
        if self._event_log is not None and finding.get(ADMISSION_KEY) != ADMISSION_UNMAPPED:
            self._emit_event(finding)
        if self._on_file_done is not None:
            self._findings_by_file.setdefault(finding["file"], []).append(finding)
        self.counter += 1

    def _emit_event(self, finding: dict) -> None:
        """Emit a JudgmentCreatedEvent to the event log.

        Absorbs the event log's own I/O and decode/malformed-payload
        failures ((OSError, ValueError, KeyError, TypeError)) so the JSONL
        write (the durable side effect) still succeeds. Anything else is a
        real bug and propagates -- ``findings_server.py``'s per-message
        ``run_isolated`` is the fault-isolation boundary that catches it
        without losing the process.
        """
        try:
            from quodeq.core.events.models import JudgmentCreatedEvent  # noqa: PLC0415
            from quodeq.core.finding_mappings import wire_dict_to_judgment  # noqa: PLC0415
            payload = wire_dict_to_judgment(finding)
            self._event_log.emit(JudgmentCreatedEvent(payload=payload))
        except (OSError, ValueError, KeyError, TypeError):  # event log must never break JSONL durability
            _logger.warning("FindingsRouter: event log emit failed (JSONL succeeded)", exc_info=True)

    def mark_file_done(
        self, *, file: str, status: str, reason: str | None = None, cause: str | None = None,
    ) -> None:
        """Append a per-file completion marker to the JSONL.

        Used by the cache layer to decide which files are safely cached.
        Lines without a matching ok marker are not persisted as cache hits.

        When ``on_file_done`` was provided at construction:
          - on ``status="ok"``: the callback is invoked synchronously with
            (file, accumulated_findings). The JSONL marker is durable BEFORE
            the callback fires, so a cache-side failure cannot lose the
            worker's completion record.
          - on ``status="error"``: the accumulated findings are popped and
            dropped without invoking the callback. The next run re-dispatches.
          - on ``status="skipped"``: like ``error`` (no cache entry), but it
            neither feeds the failure-streak breaker nor the post-run
            reachability guard. Written for files the worker cannot dispatch
            at all (API size cap / missing on disk) — an explicit record that
            the file was considered, not a transient failure to retry loudly.
        """
        allowed = (FileDoneStatus.OK, FileDoneStatus.ERROR, FileDoneStatus.SKIPPED)
        if status not in allowed:
            names = ", ".join(repr(s.value) for s in allowed)
            raise ValueError(
                f"mark_file_done: status must be one of {names}, got {status!r}"
            )
        payload: dict = {"_marker": JSONL_MARKER_FILE_DONE, "file": file, "status": status}
        if reason is not None:
            payload["reason"] = reason
        if cause is not None:  # machine-readable, beside the human reason
            payload[MARKER_CAUSE_KEY] = cause
        line = json.dumps(payload) + "\n"
        _locked_write(self._fh, line)
        if self._on_file_done is not None:
            accumulated = self._findings_by_file.pop(file, [])
            if status == FileDoneStatus.OK:
                try:
                    self._on_file_done(file, accumulated)
                except (OSError, ValueError, TypeError):  # callback failure must never lose the ok marker
                    _logger.warning(
                        "FindingsRouter: on_file_done callback raised for %s", file,
                        exc_info=True,
                    )


def write_skip_markers(jsonl_file: Path, skipped: list[str], reason: str) -> None:
    """Append ``file_done: skipped`` markers for taken-but-undispatched files.

    Invariant: every file taken from a queue must end with a marker. A
    silent drop leaves the file uncached, so every incremental run re-queues
    and re-drops it — the dim never converges (the perpetual-97% bug).
    ``skipped`` (unlike ``error``) does not feed the failure-streak breaker
    or the post-run reachability guard.
    """
    jsonl_file.parent.mkdir(parents=True, exist_ok=True)
    with open(jsonl_file, "a", encoding="utf-8") as fh:
        router = FindingsRouter(fh)
        for f in skipped:
            router.mark_file_done(file=f, status=FileDoneStatus.SKIPPED, reason=reason)
