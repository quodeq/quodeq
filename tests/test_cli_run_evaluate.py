"""Tests for CLI run_evaluate() — prereqs, input resolution, pipeline dispatch."""

from __future__ import annotations

import argparse
from pathlib import Path
from unittest.mock import patch

import pytest

from quodeq.core.run.exit_code import RunExitCode


class TestRunEvaluate:
    @patch("quodeq.cli_evaluation.check_evaluate_prereqs", side_effect=RuntimeError("no claude"))
    def test_prereqs_failure(self, mock_prereqs, capsys):
        from quodeq.cli import run_evaluate
        args = argparse.Namespace()
        result = run_evaluate(args)
        assert result == 1
        assert "no claude" in capsys.readouterr().err

    @patch("quodeq.cli_evaluation.resolve_evaluation_inputs", return_value=None)
    @patch("quodeq.cli_evaluation.check_evaluate_prereqs")
    def test_resolve_inputs_none(self, mock_prereqs, mock_resolve):
        from quodeq.cli import run_evaluate
        args = argparse.Namespace()
        result = run_evaluate(args)
        assert result == 1

    @patch("quodeq.cli_evaluation.run_pipeline_with_cleanup", return_value=0)
    @patch("quodeq.cli_evaluation.setup_run_dirs")
    @patch("quodeq.cli_evaluation.resolve_evaluation_inputs")
    @patch("quodeq.cli_evaluation.check_evaluate_prereqs")
    def test_successful_evaluate(self, mock_prereqs, mock_resolve, mock_dirs, mock_pipeline):
        from quodeq.cli import ResolvedInputs, run_evaluate
        mock_resolve.return_value = ResolvedInputs(
            src=Path("/tmp/repo"), language="python", manifest=None, dims_data={}
        )
        mock_dirs.return_value = (Path("/tmp/out"), Path("/tmp/ev"), Path("/tmp/eval"))
        args = argparse.Namespace()
        result = run_evaluate(args)
        assert result == 0
        mock_pipeline.assert_called_once()


class TestTemperatureGuard:
    """A set but unusable AI_TEMPERATURE stops the run before anything starts,
    instead of the run quietly using the default temperature."""

    @pytest.mark.parametrize(("provider", "raw"), [
        ("ollama", "warm"), ("ollama", "-0.1"), ("ollama", "2.5"), ("ollama", "nan"),
        ("claude", "0.5"), ("openrouter", "0.5"),
    ])
    def test_invalid_temperature_exits_before_the_run(self, provider, raw, monkeypatch, capsys):
        """Also a valid number for a provider that takes none, as the API answers 400."""
        from quodeq.cli import run_evaluate
        monkeypatch.setenv("AI_CMD", provider)
        monkeypatch.setenv("AI_TEMPERATURE", raw)
        with patch("quodeq.cli_evaluation.check_evaluate_prereqs") as prereqs, \
             patch("quodeq.cli_evaluation.resolve_evaluation_inputs") as resolve:
            assert run_evaluate(argparse.Namespace()) == RunExitCode.BAD_ARGUMENTS
        assert "AI_TEMPERATURE" in capsys.readouterr().err
        prereqs.assert_not_called()
        resolve.assert_not_called()

    @pytest.mark.parametrize("raw", ["", "  ", "0", "0.7", "2"])
    def test_unset_empty_or_valid_temperature_goes_on(self, raw, monkeypatch):
        from quodeq.cli import run_evaluate
        monkeypatch.setenv("AI_CMD", "ollama")
        monkeypatch.setenv("AI_TEMPERATURE", raw)
        with patch("quodeq.cli_evaluation.check_evaluate_prereqs"), \
             patch("quodeq.cli_evaluation.resolve_evaluation_inputs", return_value=None) as resolve:
            assert run_evaluate(argparse.Namespace()) == 1  # stops at the stubbed inputs
        resolve.assert_called_once()


class TestSeedGuard:
    """A set but unusable AI_SEED stops the run before anything starts,
    instead of the run quietly going out without a seed."""

    @pytest.mark.parametrize(("provider", "raw"), [
        ("ollama", "lucky"), ("ollama", "-1"), ("ollama", "1.5"), ("ollama", "4294967295"), ("ollama", "9" * 5000),
        ("claude", "42"), ("openrouter", "42"),
    ])
    def test_invalid_seed_exits_before_the_run(self, provider, raw, monkeypatch, capsys):
        """Also a valid seed for a provider that takes none."""
        from quodeq.cli import run_evaluate
        monkeypatch.setenv("AI_CMD", provider)
        monkeypatch.delenv("AI_TEMPERATURE", raising=False)
        monkeypatch.setenv("AI_SEED", raw)
        with patch("quodeq.cli_evaluation.check_evaluate_prereqs") as prereqs, \
             patch("quodeq.cli_evaluation.resolve_evaluation_inputs") as resolve:
            assert run_evaluate(argparse.Namespace()) == RunExitCode.BAD_ARGUMENTS
        assert "AI_SEED" in capsys.readouterr().err
        prereqs.assert_not_called()
        resolve.assert_not_called()

    @pytest.mark.parametrize("raw", ["", "  ", "0", "42"])
    def test_unset_empty_or_valid_seed_goes_on(self, raw, monkeypatch):
        from quodeq.cli import run_evaluate
        monkeypatch.setenv("AI_CMD", "ollama")
        monkeypatch.delenv("AI_TEMPERATURE", raising=False)
        monkeypatch.setenv("AI_SEED", raw)
        with patch("quodeq.cli_evaluation.check_evaluate_prereqs"), \
             patch("quodeq.cli_evaluation.resolve_evaluation_inputs", return_value=None) as resolve:
            assert run_evaluate(argparse.Namespace()) == 1  # stops at the stubbed inputs
        resolve.assert_called_once()


class TestFilesPerCallGuard:
    """A set but unusable QUODEQ_FILES_PER_CALL stops the run before anything
    starts, instead of the run quietly batching its calls as usual."""

    @pytest.mark.parametrize(("provider", "raw"), [
        ("ollama", "0"), ("ollama", "-1"), ("ollama", "4"), ("ollama", "1.5"), ("ollama", "one"),
        ("ollama", "9" * 5000), ("openrouter", "+1"), ("claude", "1"), ("codex", "2"),
    ])
    def test_invalid_count_exits_before_the_run(self, provider, raw, monkeypatch, capsys):
        """Also a valid count for a CLI agent, which takes its own files."""
        from quodeq.cli import run_evaluate
        monkeypatch.setenv("AI_CMD", provider)
        monkeypatch.delenv("AI_TEMPERATURE", raising=False)
        monkeypatch.delenv("AI_SEED", raising=False)
        monkeypatch.setenv("QUODEQ_FILES_PER_CALL", raw)
        with patch("quodeq.cli_evaluation.check_evaluate_prereqs") as prereqs, \
             patch("quodeq.cli_evaluation.resolve_evaluation_inputs") as resolve:
            assert run_evaluate(argparse.Namespace()) == RunExitCode.BAD_ARGUMENTS
        assert "QUODEQ_FILES_PER_CALL" in capsys.readouterr().err
        prereqs.assert_not_called()
        resolve.assert_not_called()

    @pytest.mark.parametrize(("provider", "raw"), [
        ("ollama", ""), ("ollama", "1"), ("ollama", "3"), ("openrouter", "1"), ("claude", ""),
    ])
    def test_unset_empty_or_valid_count_goes_on(self, provider, raw, monkeypatch):
        from quodeq.cli import run_evaluate
        monkeypatch.setenv("AI_CMD", provider)
        monkeypatch.delenv("AI_TEMPERATURE", raising=False)
        monkeypatch.delenv("AI_SEED", raising=False)
        monkeypatch.setenv("QUODEQ_FILES_PER_CALL", raw)
        with patch("quodeq.cli_evaluation.check_evaluate_prereqs"), \
             patch("quodeq.cli_evaluation.resolve_evaluation_inputs", return_value=None) as resolve:
            assert run_evaluate(argparse.Namespace()) == 1  # stops at the stubbed inputs
        resolve.assert_called_once()

    @pytest.mark.parametrize("provider", ["ollama", "openrouter", "no-such-endpoint"])
    @pytest.mark.parametrize("env_value", [None, "", "  "])
    def test_unset_never_looks_up_the_provider_type(self, provider, env_value):
        """A run without the setting pays nothing for it, whatever its provider."""
        from quodeq.cli_evaluation import run_files_per_call_error
        env = {"AI_CMD": provider}
        if env_value is not None:
            env["QUODEQ_FILES_PER_CALL"] = env_value
        with patch("quodeq._cli_run_config.get_provider_type", side_effect=AssertionError("looked up")):
            assert run_files_per_call_error(env) is None
