"""The no-queue gathering of an API run orders its files the same way every run.

``gather_source_files`` decides which files share a call when no queue is in
use, so its order must not follow the directory listing order.
"""
from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

from quodeq.analysis.subprocess import gather_source_files


def _target(tmp_path: Path) -> Path:
    for n in (7, 3, 11, 1, 9, 5):
        path = tmp_path / "src" / f"Case{n:02d}.java"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("class C { void run() { } }\n")  # same size: the path decides
    return tmp_path


def test_the_listing_order_does_not_change_the_no_queue_gathering(tmp_path):
    src = _target(tmp_path)
    real_walk = os.walk

    def reversed_walk(top, *args, **kwargs):
        for root, dirs, files in real_walk(top, *args, **kwargs):
            yield root, dirs, list(reversed(files))

    as_listed = gather_source_files(src)
    with patch("os.walk", reversed_walk):
        reversed_listing = gather_source_files(src)
    assert [p.name for p in as_listed] == [p.name for p in reversed_listing]
    assert [p.name for p in as_listed] == sorted(p.name for p in as_listed)
