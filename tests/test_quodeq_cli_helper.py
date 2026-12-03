"""The spawned quodeq is the one from this checkout, whatever PATH holds."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from tests._quodeq_cli import SRC_DIR, checkout_env, quodeq_command

_ORIGIN = "import importlib.util as u; print(u.find_spec('quodeq.cli').origin)"


def test_spawned_cli_module_is_under_this_checkout(tmp_path: Path) -> None:
    """From a directory outside the project, the child still imports src/quodeq."""
    argv = quodeq_command("--help")
    probe = [argv[0], "-c", _ORIGIN]
    result = subprocess.run(probe, cwd=tmp_path, env=checkout_env(),
                            capture_output=True, text=True, check=True)
    assert Path(result.stdout.strip()).resolve().is_relative_to(SRC_DIR.resolve())


def test_a_quodeq_first_on_path_is_not_what_runs(tmp_path: Path) -> None:
    """A decoy ``quodeq`` first on PATH would exit 97; the checkout's CLI exits 0."""
    decoy = tmp_path / "bin" / "quodeq"
    decoy.parent.mkdir()
    decoy.write_text("#!/bin/sh\nexit 97\n")
    decoy.chmod(0o755)
    env = checkout_env({**os.environ, "PATH": f"{decoy.parent}{os.pathsep}{os.environ.get('PATH', '')}"})
    result = subprocess.run(quodeq_command("--help"), cwd=tmp_path, env=env,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.args[0] == sys.executable
