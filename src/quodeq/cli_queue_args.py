"""``quodeq evaluate``'s model-server queue flags (wired in ``cli_server_queue``)."""
from __future__ import annotations

import argparse

_QUEUE_CLASSES = ("manual", "automated")


def add_queue_args(parser: argparse.ArgumentParser) -> None:
    """Register --queue-class, --exclusive and --queue-timeout."""
    group = parser.add_argument_group(
        "model-server queue",
        "Runs on a local model server (Ollama, oMLX, llama.cpp) take turns: one at a time.",
    )
    group.add_argument(
        "--queue-class", choices=_QUEUE_CLASSES, default=None, dest="queue_class",
        help="manual (default) goes first; automated steps aside between model calls when a "
             "manual run waits. Also QUODEQ_QUEUE_CLASS.",
    )
    group.add_argument(
        "--exclusive", action="store_true", dest="exclusive",
        help="For experiments: start once every run already in line is done, and keep later "
             "runs waiting until this one ends; never steps aside. Also QUODEQ_EXCLUSIVE=1.",
    )
    group.add_argument(
        "--queue-timeout", type=float, default=None, dest="queue_timeout", metavar="SECONDS",
        help="Give up (exit 1) after waiting this long for the server; 0 = no limit "
             "(default: 21600, six hours). Also QUODEQ_QUEUE_TIMEOUT.",
    )
