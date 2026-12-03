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
file's violations in the project's previous run (read only when the run
verifies findings, see ``subagents.verify``). That layer applies only to an
incremental run: a clean scan reads nothing from earlier runs, its cache
included, so two clean scans of the same target queue their files alike.
Whether the previous run's violations actually scored a queued file is kept
per dimension on ``RunConfig.previous_run_ranked`` and recorded in
``settings.json`` as ``file_order_previous_run``.
"""
from __future__ import annotations

from typing import Any

# The rule above, as ``settings.json`` names it.
FILE_ORDER = "priority_then_path"


def order_uses_previous_run(options: Any) -> bool:
    """True when this run may rank its files by the previous run's violations.

    A clean scan (``incremental`` off) never does. Whether one actually did
    is a separate fact: there may be no previous run, or no violation in it.
    """
    return bool(getattr(options, "incremental", False))
