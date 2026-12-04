"""parse_plan refuses a bad plan with every problem, each saying where it is."""
from __future__ import annotations

from typing import Any

import pytest

from quodeq.core.experiment import PlanError, parse_plan
from tests.core.experiment._plans import GEMMA, QWEN, plan_dict, with_section


def _problems(data: Any) -> tuple[str, ...]:
    with pytest.raises(PlanError) as caught:
        parse_plan(data)
    return caught.value.problems


def test_a_plan_that_is_not_an_object_is_refused() -> None:
    assert _problems(["not", "a", "plan"]) == ("the plan must be a JSON object, got a list",)


def test_an_unknown_key_names_the_key_it_probably_meant() -> None:
    (problem,) = _problems(plan_dict(pases=3))

    assert problem.startswith("pases is not a plan key (did you mean 'passes'?)")


def test_an_unknown_nested_key_says_where_it_is() -> None:
    (problem,) = _problems(with_section("settings", temprature=0.2))

    assert problem.startswith("settings.temprature is not a plan key (did you mean 'temperature'?)")


@pytest.mark.parametrize("key", ["name", "question", "target", "factor", "settings", "cells", "passes",
                                 "order_seed", "validity", "comparisons"])
def test_every_required_key_is_reported_missing(key: str) -> None:
    assert _problems(plan_dict(**{key: None})) == (f"{key} is missing",)


@pytest.mark.parametrize("key", ["provider", "dimensions", "time_limit_s"])
def test_required_settings_are_reported_missing(key: str) -> None:
    assert _problems(with_section("settings", **{key: None})) == (f"settings.{key} is missing",)


@pytest.mark.parametrize("key", ["valid_exits", "max_failed_files", "max_files_not_reached", "settings_as_asked"])
def test_every_validity_key_is_required(key: str) -> None:
    assert _problems(with_section("validity", **{key: None})) == (f"validity.{key} is missing",)


@pytest.mark.parametrize("passes", [0, -1, True, 1.5, "3"])
def test_passes_must_be_a_whole_number_of_at_least_one(passes: Any) -> None:
    assert _problems(plan_dict(passes=passes)) == (f"passes must be a whole number of at least 1, got {passes!r}",)


def test_a_name_must_be_a_slug() -> None:
    (problem,) = _problems(plan_dict(name="Exp 6/a"))

    assert problem.startswith("name must be a slug")


def test_a_cell_repeated_for_one_model_is_refused() -> None:
    assert _problems(plan_dict(cells={QWEN: ["none", "low", "none"]})) == (f"cells.{QWEN} repeats ['none']",)


def test_a_model_with_no_cells_is_refused() -> None:
    (problem,) = _problems(plan_dict(cells={QWEN: ["none", "low"], GEMMA: []}))

    assert problem == f"cells.{GEMMA} must be a non-empty list of effort values, got []"


def test_empty_cells_are_refused() -> None:
    problems = _problems(plan_dict(cells={}, comparisons=[]))

    assert problems == ("cells must name at least one model",)


def test_a_cell_value_that_cannot_be_a_file_name_is_refused() -> None:
    (problem,) = _problems(plan_dict(cells={QWEN: ["none", "low/high"]}, comparisons=[]))

    assert "cannot be a cell value" in problem


def test_models_that_would_share_run_ids_are_refused() -> None:
    (problem,) = _problems(plan_dict(cells={"qwen:7b": ["none"], "qwen_7b": ["none"]}, comparisons=[]))

    assert problem == "cells: models 'qwen:7b' and 'qwen_7b' would share run ids; rename one"
