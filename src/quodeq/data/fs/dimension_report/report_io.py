"""I/O adapters -- persist pre-built report dicts to disk."""
from __future__ import annotations

import logging
import os
import tempfile
from pathlib import Path

from quodeq.core.types import ScoringResult
from quodeq.core.evidence.model import Evidence
from quodeq.shared.json_state import dump_json_and_replace
from quodeq.shared.validation import validate_path_segment

from quodeq.data.fs.run_settings_store import read_run_settings
from quodeq.data.fs.dimension_report.report_assembly import build_full_report, build_dashboard_report

_logger = logging.getLogger(__name__)


def persist_json(data: dict, path: Path) -> None:
    """Atomically write a report dict as formatted JSON to *path*.

    Dashboard readers poll these files and treat a parse failure as "the
    dimension does not exist", so the destination must never hold a partial
    write: serialize to a same-directory temp file and publish via rename.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: str | None = None
    try:
        fd, tmp_path = tempfile.mkstemp(
            dir=str(path.parent), suffix=".tmp", prefix=f".{path.name}.",
        )
        dump_json_and_replace(fd, tmp_path, path, data, indent=2)
        tmp_path = None
    except OSError as exc:
        raise OSError(f"Failed to write report to {path}: {exc}") from exc
    finally:
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError as exc:
                _logger.debug("temp dimension report file not removed after a failed write: %s", exc)


def write_reports(
    evidence: Evidence, scores: ScoringResult | dict, output_dir: Path,
) -> None:
    """Build and persist full + dashboard report files (I/O adapter)."""
    full_report = build_full_report(evidence, scores)
    dashboard_report = build_dashboard_report(evidence, scores)

    dim = evidence.language
    validate_path_segment(dim)
    persist_json(full_report, output_dir / f"{dim}_full.json")
    persist_json(dashboard_report, output_dir / f"{dim}.json")


def write_dimension_report(
    evidence: Evidence, scores: ScoringResult | dict, dimension: str, output_dir: Path,
) -> None:
    """Build and persist a per-dimension report file (I/O adapter)."""
    validate_path_segment(dimension)

    report = build_dashboard_report(evidence, scores)
    report["dimension"] = dimension
    # The settings the run actually ran with; the report lives in
    # <run_dir>/evaluation, the record in <run_dir>/settings.json.
    run_settings = read_run_settings(output_dir.parent)
    if run_settings is not None:
        report["runSettings"] = run_settings
    persist_json(report, output_dir / f"{dimension}.json")
