"""The order a dimension's files are queued in, and so how they are grouped.

Every agent takes the next few files off the front of the dimension's queue
and sends them together, so the queue order decides which files share a
model call. The rule: files are ranked by their priority score, highest
first, and files with the same score by their path relative to the target
(plain string order). The ranking is a full sort on that key, so the result
depends only on the set of files to read, never on directory listing order
or hash seeds.

Most of the score comes from the target itself (path patterns, dimension
keywords, file size, import fan-in, git churn). One layer counts each
file's violations in the project's previous run. That layer applies only to
an incremental run: a clean scan reads nothing from earlier runs, its cache
included, so two clean scans of the same target queue their files alike.
"""
from __future__ import annotations

from typing import Any

# The rule above, as ``settings.json`` names it.
FILE_ORDER = "priority_then_path"


def order_uses_previous_run(options: Any) -> bool:
    """True when the previous run's violations rank this run's files.

    Only an incremental run that verifies findings reads them; a clean scan
    (``incremental`` off) never does.
    """
    return bool(getattr(options, "incremental", False)) and bool(
        getattr(options, "verify_findings", False))
