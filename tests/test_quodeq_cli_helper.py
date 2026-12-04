"""The spawned quodeq is the one from this checkout, whatever PATH holds."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests._quodeq_cli import SRC_DIR, checkout_env, console_script, quodeq_command

_ORIGIN = "import importlib.util as u; print(u.find_spec('quodeq.cli').origin)"


def _origin(python: str, env: dict[str, str], cwd: Path) -> Path:
    """Where *python* imports quodeq.cli from, run from *cwd* with *env*."""
    result = subprocess.run([python, "-c", _ORIGIN], cwd=cwd, env=env,
                            capture_output=True, text=True, check=True)
    return Path(result.stdout.strip()).resolve()


def test_command_names_this_interpreter_not_a_program_on_path() -> None:
    """argv[0] is this test's interpreter by absolute path, never a name PATH resolves."""
    argv = quodeq_command("--help")
    assert Path(argv[0]).is_absolute()
    assert argv[:3] == [sys.executable, "-m", "quodeq.cli"]


def test_spawned_cli_module_is_under_this_checkout(tmp_path: Path) -> None:
    """From a directory outside the project, the child still imports src/quodeq."""
    origin = _origin(quodeq_command()[0], checkout_env(tmp_path / "home"), tmp_path)
    assert origin.is_relative_to(SRC_DIR.resolve())


def test_checkout_env_refuses_the_real_quodeq_dir(tmp_path: Path) -> None:
    """A QUODEQ_DIR inside the real ~/.quodeq would let the child write there."""
    real = Path.home() / ".quodeq" / "dry-runs"
    with pytest.raises(AssertionError, match="real"):
        checkout_env(tmp_path / "home", {**os.environ, "QUODEQ_DIR": str(real)})


def test_installed_console_script_runs_this_checkout(tmp_path: Path) -> None:
    """The ``quodeq`` script next to this interpreter runs and imports src/quodeq."""
    script = console_script()
    if not script.exists():
        pytest.skip(f"no quodeq console script next to {sys.executable}: the project is not installed")
    env = checkout_env(tmp_path / "home")
    result = subprocess.run([str(script), "--help"], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "evaluate" in result.stdout
    # The script's own install, without the PYTHONPATH the helper adds: a venv
    # installed from another checkout would run that checkout's code.
    env.pop("PYTHONPATH")
    origin = _origin(sys.executable, env, tmp_path)
    assert origin.is_relative_to(SRC_DIR.resolve()), f"the console script imports quodeq from {origin}"
