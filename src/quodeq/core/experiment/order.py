"""Expand a plan into its ordered runs: every pass holds every cell once, shuffled per pass.

The scheme is the one the reasoning-effort experiments already ran with
(``run_experiment_v2.py``, order ``shuffle-per-pass``), kept as it is so a
plan written for one of them gives the very same order:

- the cells of a pass are listed in plan order (models in the order the
  plan names them, each model's values in its order), not sorted;
- they are shuffled with ``random.Random(f"{order_seed}:{pass_no}")``. A
  text seed is hashed with SHA-512 (seeding version 2, the default since
  Python 3.2) and ``shuffle`` draws through ``getrandbits``, so the same seed
  gives the same order on every Python 3 this package supports;
- when a pass would open with the cell the previous pass closed with, its
  first two runs swap, so no cell runs twice in a row across a pass boundary.

Drift over a day (a warm server, other load) then never lines up with one cell.
"""
from __future__ import annotations

import random

from quodeq.core.experiment.model import ExperimentPlan, PlannedRun

_SWAP_MIN = 2  # a pass needs two cells for its first two runs to swap


def run_id(model: str, cell: str, pass_no: int) -> str:
    """The stable id of one run: ``qwen3.8_27b-mlx__low__p2``.

    The same spelling as the experiments' run ids, so their logs and
    manifests keep lining up: ':' and '/' in the model name become '_'.
    """
    return f"{model.replace(':', '_').replace('/', '_')}__{cell}__p{pass_no}"


def pass_order(plan: ExperimentPlan, pass_no: int) -> list[tuple[str, str]]:
    """The (model, cell) pairs of one pass, shuffled with the pass's own seed (before the boundary swap)."""
    cells = [(mc.model, value) for mc in plan.cells for value in mc.values]
    random.Random(f"{plan.order_seed}:{pass_no}").shuffle(cells)
    return cells


def expand_runs(plan: ExperimentPlan) -> tuple[PlannedRun, ...]:
    """Every run of the plan, in the order they are to be run."""
    pairs: list[tuple[int, str, str]] = []
    previous_last: tuple[str, str] | None = None
    for pass_no in range(1, plan.passes + 1):
        cells = pass_order(plan, pass_no)
        if previous_last is not None and len(cells) >= _SWAP_MIN and cells[0] == previous_last:
            cells[0], cells[1] = cells[1], cells[0]
        pairs += [(pass_no, model, cell) for model, cell in cells]
        previous_last = cells[-1]
    return tuple(
        PlannedRun(order=i, pass_no=p, model=m, cell=c, run_id=run_id(m, c, p))
        for i, (p, m, c) in enumerate(pairs, 1)
    )
