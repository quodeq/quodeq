import subprocess

import pytest

from tests._quodeq_cli import checkout_env, quodeq_command

# The code under test sets PYTHONUTF8 / QUODEQ_WEBVIEW_TOKEN for the process;
# restore os.environ wholesale so the env-leak guard in tests/conftest.py stays green.
pytestmark = pytest.mark.usefixtures("restore_environ")


def test_cli_help_includes_dashboard(tmp_path):
    result = subprocess.run(
        quodeq_command("--help"),
        env=checkout_env(tmp_path / "home"),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "dashboard" in result.stdout
    assert "evaluate" in result.stdout


def test_cli_dashboard_help(tmp_path):
    result = subprocess.run(
        quodeq_command("dashboard", "--help"),
        env=checkout_env(tmp_path / "home"),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "quodeq dashboard" in result.stdout


def test_cli_dashboard_passes_subcommand_args(monkeypatch):
    captured = {}

    def fake_dashboard_main(argv):
        captured["argv"] = argv
        return 0

    monkeypatch.setattr("quodeq.cli.dashboard_main", fake_dashboard_main)

    result = __import__("quodeq.cli", fromlist=["main"]).main(["dashboard"])

    assert result == 0
    assert captured["argv"] == []
