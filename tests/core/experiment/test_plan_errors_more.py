"""parse_plan refuses bad comparisons, validity rules and pass-through settings."""
from __future__ import annotations

from typing import Any

import pytest

from quodeq.core.experiment import PlanError, parse_plan
from tests.core.experiment._plans import GEMMA, QWEN, plan_dict, with_section


def _problems(data: Any) -> tuple[str, ...]:
    with pytest.raises(PlanError) as caught:
        parse_plan(data)
    return caught.value.problems


def test_a_comparison_naming_a_cell_outside_the_grid_is_refused() -> None:
    (problem,) = _problems(plan_dict(comparisons=[{"model": QWEN, "a": "none", "b": "high"}]))

    assert problem == f"comparisons[0] names ['high'] for {QWEN}, which is not in its cells ['none', 'low']"


def test_a_comparison_naming_a_model_without_cells_is_refused() -> None:
    (problem,) = _problems(plan_dict(comparisons=[{"model": GEMMA, "a": "none", "b": "on"}]))

    assert problem == f"comparisons[0].model '{GEMMA}' has no cells; models with cells: ['{QWEN}']"


def test_a_cell_compared_with_itself_is_refused() -> None:
    (problem,) = _problems(plan_dict(comparisons=[{"model": QWEN, "a": "low", "b": "low"}]))

    assert problem == f"comparisons[0] compares {QWEN} low with itself"


def test_the_same_comparison_twice_is_refused_in_either_direction() -> None:
    twice = [{"model": QWEN, "a": "none", "b": "low"}, {"model": QWEN, "a": "low", "b": "none"}]

    assert _problems(plan_dict(comparisons=twice)) == (f"comparisons[1] repeats the comparison {QWEN} low against none",)


def test_a_comparison_with_a_missing_side_is_refused() -> None:
    assert _problems(plan_dict(comparisons=[{"model": QWEN, "a": "none"}])) == ("comparisons[0].b is missing",)


def test_repeated_exit_codes_are_refused() -> None:
    (problem,) = _problems(with_section("validity", valid_exits=[0, 5, 0]))

    assert problem == "validity.valid_exits must be distinct whole exit codes, got [0, 5, 0]"


def test_settings_as_asked_must_be_true_or_false() -> None:
    (problem,) = _problems(with_section("validity", settings_as_asked="yes"))

    assert problem == "validity.settings_as_asked must be true or false, got text"


def test_extra_args_may_not_pass_what_the_runner_passes() -> None:
    (problem,) = _problems(with_section("settings", extra_args=["--exclusive", "--time-limit=60"]))

    assert problem == "settings.extra_args may not pass ['--time-limit']: the runner passes them from the plan"


def test_extra_env_may_not_set_what_the_runner_sets() -> None:
    (problem,) = _problems(with_section("settings", extra_env={"AI_EFFORT": "high", "OTHER": "1"}))

    assert problem == "settings.extra_env may not set ['AI_EFFORT']: the runner sets them from the plan"


def test_a_temperature_must_be_a_number() -> None:
    assert _problems(with_section("settings", temperature="0.2")) == ("settings.temperature must be a number, got '0.2'",)


def test_repeated_dimensions_are_refused() -> None:
    (problem,) = _problems(with_section("settings", dimensions=["security", "security"]))

    assert problem == "settings.dimensions repeats ['security']"


def test_every_problem_is_reported_at_once() -> None:
    data = plan_dict(passes=0, order_seed="x", name="")

    error = pytest.raises(PlanError, parse_plan, data).value

    assert len(error.problems) == 3
    assert str(error).startswith("the experiment plan has 3 problems:\n  - ")
