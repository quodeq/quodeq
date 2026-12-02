"""Write a dimension's per-file records when it ends.

Folds the evidence ``file_done`` markers (what was read or failed) and the
call log (attempts, cut answers, time, tokens) into one record per file, in
``<run_dir>/file_records/<dim>.jsonl``. Built from the same inputs as the
dimension's coverage, so the records add up to it; a mismatch is logged.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from quodeq.core.observability import NULL_LOG, LogSink
from quodeq.core.evidence.model import Evidence, evidence_coverage
from quodeq.core.run.file_outcomes import DimensionFiles, build_file_outcomes, outcome_coverage
from quodeq.data.fs.evidence_markers import latest_file_status
from quodeq.data.fs.file_records_store import read_calls, write_file_outcomes

if TYPE_CHECKING:
    from quodeq.analysis.cache._dimension_context import CacheContext
    from quodeq.analysis.run_types import RunConfig


def record_file_outcomes(
    config: RunConfig, cctx: CacheContext, evidence: Evidence | None, *, log: LogSink = NULL_LOG,
) -> None:
    """Write the dimension's per-file records; a run without a run dir has none."""
    run_dir = config.run_dir
    if run_dir is None or not cctx.dimension:
        return
    dim = DimensionFiles(
        dimension=cctx.dimension, files=cctx.files, misses=cctx.classify.misses,
        last_status=latest_file_status(cctx.jsonl), excluded=cctx.excluded_files,
    )
    records = build_file_outcomes(dim, read_calls(run_dir, cctx.dimension))
    write_file_outcomes(run_dir, cctx.dimension, [r.to_dict() for r in records])
    expected = evidence_coverage(evidence) if evidence is not None else None
    if expected is not None and expected != outcome_coverage(records):
        log.warning(
            f"[{cctx.dimension}] per-file records ({outcome_coverage(records).to_dict()}) "
            f"do not add up to the coverage ({expected.to_dict()})"
        )
