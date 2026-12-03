"""Two runs of the same target queue and batch their files alike.

The queue order decides which files share a model call (``analysis.file_order``),
so it must be a function of the set of files to read: not of the input
order, the directory listing order, the hash seed, or (on a clean scan) the
project's previous run.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from quodeq.analysis.file_order import FILE_ORDER, order_uses_previous_run
from quodeq.analysis.subagents.priority import PriorityContext, prioritize_files
from quodeq.analysis.subprocess import batch_files_by_size

# Same-sized files, so the size layers tie and the path decides.
_NAMES = [f"src/Case{n:02d}.java" for n in (7, 3, 11, 1, 9, 5, 2, 8)]


def _target(tmp_path: Path, names=_NAMES) -> Path:
    for name in names:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("class C { void run() { } }\n")
    return tmp_path


def _batches(src: Path, files: list[str], **ctx) -> list[list[str]]:
    ordered = prioritize_files(files, src, "security", context=PriorityContext(**ctx))
    chunks = [ordered[i:i + 3] for i in range(0, len(ordered), 3)]  # one queue take each
    return [[p.name for p in b] for c in chunks
            for b in batch_files_by_size([src / f for f in c], 30000)]


def test_input_order_does_not_change_the_batches(tmp_path):
    src = _target(tmp_path)
    assert _batches(src, _NAMES) == _batches(src, list(reversed(_NAMES)))
    assert _batches(src, _NAMES) == _batches(src, sorted(_NAMES, key=hash))


def test_ties_break_by_path(tmp_path):
    src = _target(tmp_path)
    ordered = prioritize_files(_NAMES, src, "security", context=PriorityContext())
    assert ordered == sorted(_NAMES)


def test_a_changed_file_set_is_ordered_by_the_same_rule(tmp_path):
    src = _target(tmp_path)
    subset = _NAMES[2:7]
    first = prioritize_files(subset, src, "security", context=PriorityContext())
    again = prioritize_files(list(reversed(subset)), src, "security", context=PriorityContext())
    full = prioritize_files(_NAMES, src, "security", context=PriorityContext())
    assert first == again == [f for f in full if f in subset]


def test_a_clean_scan_ignores_the_previous_runs_violations(tmp_path):
    src = _target(tmp_path)
    previous = {"src/Case09.java": 4, "src/Case02.java": 1}
    ctx = {"evidence_dir": tmp_path, "config": object()}
    with patch("quodeq.analysis.subagents.priority.compute_previous_violations",
               return_value=previous):
        incremental = prioritize_files(_NAMES, src, "security",
                                       context=PriorityContext(**ctx, use_previous_run=True))
        clean = prioritize_files(_NAMES, src, "security",
                                 context=PriorityContext(**ctx, use_previous_run=False))
    assert incremental[:2] == ["src/Case09.java", "src/Case02.java"]
    assert clean == sorted(_NAMES)


def test_only_an_incremental_verifying_run_reads_the_previous_run():
    def opts(incremental, verify):
        return SimpleNamespace(incremental=incremental, verify_findings=verify)
    assert order_uses_previous_run(opts(True, True)) is True
    assert order_uses_previous_run(opts(False, True)) is False
    assert order_uses_previous_run(opts(True, False)) is False
    assert order_uses_previous_run(None) is False


_HASH_SEED_SCRIPT = """
import json, sys
from pathlib import Path
from quodeq.analysis.subagents.priority import PriorityContext, prioritize_files
src = Path(sys.argv[1])
names = json.loads(sys.argv[2])
print(json.dumps(prioritize_files(names, src, "security", context=PriorityContext())))
"""


def test_the_hash_seed_does_not_change_the_order(tmp_path):
    src = _target(tmp_path)
    shuffled = list(reversed(_NAMES))

    def order_under(seed: str) -> list[str]:
        env = {**os.environ, "PYTHONHASHSEED": seed}
        out = subprocess.run(
            [sys.executable, "-c", _HASH_SEED_SCRIPT, str(src), json.dumps(shuffled)],
            env=env, capture_output=True, text=True, check=True, timeout=60,
        )
        return json.loads(out.stdout.strip().splitlines()[-1])

    assert order_under("1") == order_under("4242") == sorted(_NAMES)


def test_the_order_rule_has_a_name_for_settings():
    assert FILE_ORDER == "priority_then_path"


def _queue_order(src: Path, *, incremental: bool) -> list[str]:
    from quodeq.analysis.manifest import AnalysisTarget, SourceManifest
    from quodeq.analysis.run_types import RunConfig
    from quodeq.analysis.runner import AnalysisOptions
    from quodeq.analysis.subagents.source_files import list_source_files

    target = AnalysisTarget(name="java", language="java", category="backend",
                            source_files=list(reversed(_NAMES)), total_files=len(_NAMES))
    config = RunConfig(src=src, language="java", options=AnalysisOptions(incremental=incremental),
                       target=target, manifest=SourceManifest(targets=[target], total_files=len(_NAMES)))
    with patch("quodeq.analysis.subagents.priority.compute_previous_violations",
               return_value={"src/Case11.java": 3}):
        files, _ext, _excluded = list_source_files(config, "security")
    return files


def test_the_queue_of_a_clean_scan_does_not_follow_the_previous_run(tmp_path):
    src = _target(tmp_path)
    assert _queue_order(src, incremental=False) == sorted(_NAMES)
    assert _queue_order(src, incremental=True)[0] == "src/Case11.java"
