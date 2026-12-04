"""expand_runs gives every cell once per pass, in the order the effort experiments already ran with.

The expected orders below were produced by ``make_plan`` of the reference
runner (run_experiment_v2.py, order ``shuffle-per-pass``) for the same cells
and seed, so a plan written for one of those experiments runs in the same order.
"""
from __future__ import annotations

from collections import Counter

from quodeq.core.experiment import expand_runs, parse_plan, run_id
from tests.core.experiment._plans import GEMMA, QWEN, plan_dict

_REFERENCE_006A = [
    (QWEN, "low", 1), (QWEN, "none", 1),
    (QWEN, "low", 2), (QWEN, "none", 2),
    (QWEN, "low", 3), (QWEN, "none", 3),
]

# Two models, six cells, four passes, seed 7: big enough that a different
# shuffle or a missing boundary swap would show.
_REFERENCE_TWO_MODELS = [
    (QWEN, "medium", 1), (QWEN, "none", 1), (QWEN, "low", 1), (GEMMA, "on", 1), (QWEN, "high", 1), (GEMMA, "none", 1),
    (QWEN, "low", 2), (GEMMA, "none", 2), (QWEN, "medium", 2), (QWEN, "high", 2), (GEMMA, "on", 2), (QWEN, "none", 2),
    (QWEN, "medium", 3), (QWEN, "low", 3), (QWEN, "high", 3), (GEMMA, "none", 3), (GEMMA, "on", 3), (QWEN, "none", 3),
    (GEMMA, "none", 4), (QWEN, "medium", 4), (QWEN, "none", 4), (QWEN, "high", 4), (GEMMA, "on", 4), (QWEN, "low", 4),
]


def _two_model_plan():
    cells = {GEMMA: ["none", "on"], QWEN: ["none", "low", "medium", "high"]}
    return parse_plan(plan_dict(cells=cells, passes=4, order_seed=7, comparisons=[]))


def test_experiment_006a_runs_in_the_reference_order() -> None:
    runs = expand_runs(parse_plan(plan_dict()))

    assert [(r.model, r.cell, r.pass_no) for r in runs] == _REFERENCE_006A
    assert [r.order for r in runs] == [1, 2, 3, 4, 5, 6]


def test_a_two_model_grid_runs_in_the_reference_order() -> None:
    runs = expand_runs(_two_model_plan())

    assert [(r.model, r.cell, r.pass_no) for r in runs] == _REFERENCE_TWO_MODELS


def test_every_pass_holds_every_cell_once() -> None:
    runs = expand_runs(_two_model_plan())

    per_pass = Counter((r.pass_no, r.model, r.cell) for r in runs)
    assert len(runs) == 24
    assert set(per_pass.values()) == {1}


def test_no_cell_runs_twice_in_a_row() -> None:
    runs = expand_runs(_two_model_plan())

    pairs = [(r.model, r.cell) for r in runs]
    assert all(a != b for a, b in zip(pairs, pairs[1:]))


def test_the_order_is_the_same_on_every_call() -> None:
    plan = _two_model_plan()

    assert expand_runs(plan) == expand_runs(plan)


def test_another_seed_gives_another_order() -> None:
    other = parse_plan(plan_dict(cells={GEMMA: ["none", "on"], QWEN: ["none", "low", "medium", "high"]},
                                 passes=4, order_seed=8, comparisons=[]))

    assert [(r.model, r.cell) for r in expand_runs(other)] != [(m, c) for m, c, _p in _REFERENCE_TWO_MODELS]


def test_run_ids_follow_the_experiments_spelling() -> None:
    runs = expand_runs(parse_plan(plan_dict()))

    assert run_id("org/model:7b", "low@t0.3", 2) == "org_model_7b__low@t0.3__p2"
    assert [r.run_id for r in runs[:2]] == ["qwen3.8_27b-mlx__low__p1", "qwen3.8_27b-mlx__none__p1"]
