"""plan_hash fingerprints the validated plan: same science, same hash; any change, a new one."""
from __future__ import annotations

import pytest

from quodeq.core.experiment import canonical_plan, parse_plan, plan_hash
from quodeq.core.experiment.digest import EXCLUDED_FROM_HASH, PLAN_FORMAT
from tests.core.experiment._plans import GEMMA, QWEN, plan_dict, with_section

_BASE = plan_hash(parse_plan(plan_dict()))


def test_the_hash_is_a_sha256_hex_digest() -> None:
    assert len(_BASE) == 64
    assert int(_BASE, 16) >= 0


def test_the_hash_is_pinned_for_experiment_006a() -> None:
    """If this changes, every hash recorded under the old rules stops matching: change the rules with PLAN_FORMAT."""
    assert _BASE == "617217499c0beff75653ee9e7ae6b4fce51aba96bc2ce7dbce7e53a7252362f7"


def test_key_order_and_comments_do_not_change_the_hash() -> None:
    data = plan_dict(_comment="another comment")
    reordered = dict(reversed(list(data.items())))

    assert plan_hash(parse_plan(reordered)) == _BASE


def test_extra_env_order_and_whole_temperatures_do_not_change_the_hash() -> None:
    one = with_section("settings", temperature=1, extra_env={"A": "1", "B": "2"})
    two = with_section("settings", temperature=1.0, extra_env={"B": "2", "A": "1"})

    assert plan_hash(parse_plan(one)) == plan_hash(parse_plan(two))


@pytest.mark.parametrize("change", [
    {"passes": 4},
    {"order_seed": 1},
    {"question": "Another question?"},
    {"expected_findings": "expected.csv"},
    {"cells": {QWEN: ["low", "none"]}},
    {"comparisons": []},
])
def test_a_changed_plan_has_another_hash(change: dict) -> None:
    assert plan_hash(parse_plan(plan_dict(**change))) != _BASE


def test_a_changed_fixed_setting_has_another_hash() -> None:
    assert plan_hash(parse_plan(with_section("settings", max_output_tokens=8192))) != _BASE


def test_model_order_is_part_of_the_plan() -> None:
    one = plan_dict(cells={QWEN: ["none", "low"], GEMMA: ["on"]})
    two = plan_dict(cells={GEMMA: ["on"], QWEN: ["none", "low"]})

    assert plan_hash(parse_plan(one)) != plan_hash(parse_plan(two))


def test_no_field_is_left_out_of_the_hash_yet() -> None:
    blob = canonical_plan(parse_plan(plan_dict()))

    assert EXCLUDED_FROM_HASH == frozenset()
    assert blob["plan_format"] == PLAN_FORMAT
    assert set(blob) == {
        "plan_format", "name", "question", "target", "factor", "settings", "cells", "passes",
        "order_seed", "validity", "comparisons", "expected_findings",
    }
