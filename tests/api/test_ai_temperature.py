"""Tests for the temperature plumbing: evaluate payload ``aiTemperature`` ->
AI_TEMPERATURE env -> AnalysisOptions.ai_temperature (the cache key) and the
API call's temperature (see tests/analysis/test_run_env_temperature.py)."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from quodeq.cli_evaluation import ResolvedInputs, build_run_config
from quodeq.cli_parser import build_parser


@pytest.mark.parametrize(("env", "expected"), [({"AI_TEMPERATURE": "0.4"}, 0.4), ({}, None)])
def test_cli_reads_the_run_temperature_from_env(tmp_path: Path, env, expected) -> None:
    (tmp_path / "app.py").write_text("")
    args = build_parser().parse_args(["evaluate", str(tmp_path), "-d", "security"])
    inputs = ResolvedInputs(src=tmp_path, language="python", manifest=None, dims_data={})
    with patch("quodeq.cli_evaluation.get_ai_model", return_value="m"):
        config = build_run_config(
            args, inputs=inputs, reports_root=tmp_path, evidence_dir=tmp_path,
            env={"HOME": str(tmp_path), **env},
        )
    assert config.options.ai_temperature == expected
