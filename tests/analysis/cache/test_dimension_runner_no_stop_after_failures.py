"""With ``stop_after_failures`` off (``--research``) files failing in a row never stop a dimension."""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from quodeq.analysis.cache.dimension_runner import CacheRunOptions, process_dimension_with_cache
from quodeq.shared import cancellation
from tests.analysis.cache.conftest import _make_callbacks, _make_ctx, _make_dummy_evidence, _setup

_FAILED_FILES = 6


def test_every_file_is_tried_and_the_failures_counted(tmp_path: Path, cache):
    """A threshold that would trip at 2 lets six failures through: the dimension ends as done."""
    cancellation.reset()
    config, _src = _setup(tmp_path, {"a.py": "x"})
    options = replace(config.options, failure_streak_threshold=2, stop_after_failures=False)
    config = replace(config, options=options)
    evidence_dir = config.work_dir or config.src

    def failing_dispatcher(config, dim_id, idx, ctx, callbacks, **_):
        jsonl = evidence_dir / f"{dim_id}_evidence.jsonl"
        jsonl.parent.mkdir(parents=True, exist_ok=True)
        with jsonl.open("a") as out:
            for i in range(_FAILED_FILES):
                out.write(json.dumps({"_marker": "file_done", "file": f"f{i}.py", "status": "error"}) + "\n")
        return _make_dummy_evidence(files_read=_FAILED_FILES)

    try:
        evidence = process_dimension_with_cache(
            config, "security", idx=1, ctx=_make_ctx(),
            opts=CacheRunOptions(callbacks=_make_callbacks(), cache=cache, dispatcher=failing_dispatcher),
        )
        assert evidence is not None and evidence.exit_reason != "failure_streak"
        assert not cancellation.is_cancelled()
    finally:
        cancellation.reset()
