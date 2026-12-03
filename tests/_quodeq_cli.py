"""Spawn quodeq from this checkout, never whichever ``quodeq`` is on PATH.

A test that runs ``quodeq`` or ``uv run quodeq`` by name gets the first
``quodeq`` on PATH. From a directory outside the project that is often the
installed release (``~/.local/bin/quodeq``), not the code under test, so the
test passes or fails on the wrong program. ``sys.executable -m`` alone is not
enough either: the child imports quodeq from that interpreter's site-packages,
while pytest imports it from ``src/`` (``pythonpath`` in pyproject.toml), and
the two differ when one checkout's venv runs another checkout's tests.

Every test that spawns quodeq builds its argv with :func:`quodeq_command` and
its environment with :func:`checkout_env`, so the child imports the same
``src/quodeq`` the test process does.
"""
from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"


def quodeq_command(*args: str, module: str = "quodeq.cli") -> list[str]:
    """Argv running *module* (the CLI by default) with this test's interpreter."""
    return [sys.executable, "-m", module, *args]


def checkout_env(base: Mapping[str, str] | None = None) -> dict[str, str]:
    """A copy of *base* (default ``os.environ``) that imports quodeq from this checkout."""
    env = dict(os.environ if base is None else base)
    prior = env.get("PYTHONPATH")
    env["PYTHONPATH"] = os.pathsep.join([str(SRC_DIR), prior] if prior else [str(SRC_DIR)])
    return env
