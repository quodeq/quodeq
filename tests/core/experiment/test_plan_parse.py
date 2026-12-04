"""parse_plan turns a valid plan dict into frozen data."""
from __future__ import annotations

import dataclasses

import pytest

from quodeq.core.experiment import (
    Comparison, ExperimentPlan, FixedSettings, ModelCells, ValidityRule, parse_plan,
)
from tests.core.experiment._plans import GEMMA, QWEN, plan_dict, with_section


def test_experiment_006a_reads_into_a_plan() -> None:
    plan = parse_plan(plan_dict())

    assert isinstance(plan, ExperimentPlan)
    assert (plan.name, plan.factor, plan.passes, plan.order_seed) == ("006a-qwen-effort-200", "effort", 3, 20261204)
    assert plan.target == "~/quodeq/repos/BenchmarkJava-200"
    assert plan.cells == (ModelCells(model=QWEN, values=("none", "low")),)
    assert plan.comparisons == (Comparison(model=QWEN, a="none", b="low"),)
    assert plan.expected_findings is None


def test_fixed_settings_keep_the_names_settings_json_uses() -> None:
    settings = parse_plan(plan_dict()).settings

    assert settings == FixedSettings(
        provider="ollama", dimensions=("security",), time_limit_s=21600, max_output_tokens=16384,
        n_subagents=1, extra_args=("--exclusive", "--queue-timeout", "14400"), extra_env=(),
    )


def test_the_validity_rule_is_read_as_registered() -> None:
    assert parse_plan(plan_dict()).validity == ValidityRule(
        valid_exits=(0, 5), max_failed_files=20, max_files_not_reached=0, settings_as_asked=True,
    )


def test_optional_sampling_settings_are_read() -> None:
    data = with_section("settings", temperature=0, seed=42, files_per_call=1, extra_env={"B": "2", "A": "1"})

    settings = parse_plan(data).settings

    assert (settings.temperature, settings.seed, settings.files_per_call) == (0.0, 42, 1)
    assert settings.extra_env == (("A", "1"), ("B", "2"))


def test_cells_keep_plan_order_for_every_model() -> None:
    data = plan_dict(cells={QWEN: ["low", "none", "high"], GEMMA: ["on", "none"]})

    plan = parse_plan(data)

    assert [(mc.model, mc.values) for mc in plan.cells] == [(QWEN, ("low", "none", "high")), (GEMMA, ("on", "none"))]


def test_comments_and_optional_keys_are_accepted() -> None:
    data = plan_dict(expected_findings="expected/owasp-200.csv", comparisons=[], _note="free text")

    plan = parse_plan(data)

    assert plan.expected_findings == "expected/owasp-200.csv"
    assert plan.comparisons == ()


def test_the_plan_is_frozen() -> None:
    plan = parse_plan(plan_dict())

    with pytest.raises(dataclasses.FrozenInstanceError):
        plan.passes = 4  # type: ignore[misc]
