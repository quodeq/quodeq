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
``src/quodeq`` the test process does and never writes under the real home.
"""
from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
# Read once at import, before any test can point HOME elsewhere.
_REAL_QUODEQ_DIR = (Path.home() / ".quodeq").resolve()


def quodeq_command(*args: str, module: str = "quodeq.cli") -> list[str]:
    """Argv running *module* (the CLI by default) with this test's interpreter."""
    return [sys.executable, "-m", module, *args]


def console_script() -> Path:
    """The ``quodeq`` console script installed next to this test's interpreter.

    Never looked up on PATH: it may not exist (a plain ``python -m pytest``
    without an install), and callers skip then.
    """
    name = "quodeq.exe" if sys.platform == "win32" else "quodeq"
    return Path(sys.executable).parent / name


def checkout_env(home: Path, base: Mapping[str, str] | None = None) -> dict[str, str]:
    """A copy of *base* (default ``os.environ``) that imports quodeq from this
    checkout and keeps the child out of the real home.

    *home* (a per-test temporary folder) becomes HOME and USERPROFILE, and
    QUODEQ_DIR defaults under it. The autouse fixture in conftest already
    points QUODEQ_DIR at a temporary folder; a QUODEQ_DIR inside the real
    ``~/.quodeq`` is refused here so no caller can leak into it.
    """
    env = dict(os.environ if base is None else base)
    home.mkdir(parents=True, exist_ok=True)
    env["HOME"] = env["USERPROFILE"] = str(home)
    env.setdefault("QUODEQ_DIR", str(home / ".quodeq"))
    quodeq_dir = Path(env["QUODEQ_DIR"]).resolve()
    if quodeq_dir == _REAL_QUODEQ_DIR or quodeq_dir.is_relative_to(_REAL_QUODEQ_DIR):
        raise AssertionError(f"a spawned quodeq would write under the real {_REAL_QUODEQ_DIR}")
    prior = env.get("PYTHONPATH")
    env["PYTHONPATH"] = os.pathsep.join([str(SRC_DIR), prior] if prior else [str(SRC_DIR)])
    return env
