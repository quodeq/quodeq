"""Which standards a run evaluated against, for the run's ``settings.json``.

Per dimension, the same hash the per-file cache stamps on its entries as
``standards_hash`` (the compiled standard plus the project's threshold
overrides, ``fingerprint.hash_standards``), the standard's own ``version``
field and whether overrides changed it. A dimension that comes from the
evaluators directory instead of the compiled one is hashed as a plain file.
``prompts_sha256`` is the cache's ``prompts_hash`` of the rules-bearing
prompts, the other text that decides what counts as a finding.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from quodeq.analysis.cache.dimension_helpers import hash_prompts_combined
from quodeq.analysis.fingerprint import hash_file, hash_standards
from quodeq.data.fs.standards_loader import known_dimension_ids

if TYPE_CHECKING:
    from quodeq.analysis.run_types import RunConfig

SOURCE_COMPILED = "compiled"
SOURCE_EVALUATORS = "evaluators"


def _version(path: Path) -> str | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    version = data.get("version") if isinstance(data, dict) else None
    return str(version) if version not in (None, "") else None


def _dimension_record(config: RunConfig, dimension: str) -> dict[str, Any]:
    standards_dir = config.standards_dir
    if standards_dir is not None:
        effective = hash_standards(standards_dir, dimension, config.standards_settings)
        if effective is not None:
            compiled = standards_dir / "compiled" / f"{dimension}.json"
            return {
                "source": SOURCE_COMPILED,
                "sha256": effective,
                "version": _version(compiled),
                "overrides": effective != hash_standards(standards_dir, dimension),
            }
    if config.evaluators_dir is not None:
        path = config.evaluators_dir / f"{dimension}.json"
        digest = hash_file(path) if path.is_file() else None
        if digest is not None:
            return {"source": SOURCE_EVALUATORS, "sha256": digest, "version": _version(path), "overrides": False}
    return {"source": None, "sha256": None}


def standards_record(config: RunConfig) -> dict[str, Any]:
    """The standards section of the run record."""
    dimensions = list(config.options.dimensions or [])
    if not dimensions:
        compiled = config.standards_dir / "compiled" if config.standards_dir else None
        dimensions = sorted(known_dimension_ids(compiled, config.evaluators_dir))
    return {
        "dimensions": {dim: _dimension_record(config, dim) for dim in dimensions},
        "prompts_sha256": hash_prompts_combined(config.prompts_dir) or None,
    }
