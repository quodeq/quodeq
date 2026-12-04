"""Read and validate an experiment plan given as a dict (already loaded from JSON).

``parse_plan`` returns a complete ``ExperimentPlan`` or raises ``PlanError``
listing every problem found, each with the dotted place it is at. Cells keep
the order the plan gives them in: that order feeds the run order (see
``order.py``), so it is part of the plan.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from quodeq.core.experiment import passthrough
from quodeq.core.experiment.fields import Section, is_whole, kind_of, unique_texts
from quodeq.core.experiment.model import (
    Comparison, ExperimentPlan, FixedSettings, ModelCells, PlanError, ValidityRule,
)
from quodeq.core.experiment.order import run_id

PLAN_KEYS = (
    "name", "question", "target", "factor", "settings", "cells", "passes", "order_seed",
    "validity", "comparisons", "expected_findings",
)
SETTINGS_KEYS = (
    "provider", "dimensions", "time_limit_s", "temperature", "seed", "max_output_tokens",
    "files_per_call", "n_subagents", "extra_args", "extra_env",
)
VALIDITY_KEYS = ("valid_exits", "max_failed_files", "max_files_not_reached", "settings_as_asked")
COMPARISON_KEYS = ("model", "a", "b")

# A name becomes a folder name: lower case letters, digits, "-" and "_".
NAME_PATTERN = re.compile(r"[a-z0-9][a-z0-9_-]{0,79}")
# Model tags as model servers write them: "qwen3.8:27b-mlx", "org/model".
MODEL_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]*")
# A cell value lands in run ids and file names: "none", "low", "low@t0.3".
CELL_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._@-]*")
_CELLS_KEY = "cells"
_COMPARISONS_KEY = "comparisons"


def parse_plan(data: Any) -> ExperimentPlan:
    """The validated plan in *data*, or ``PlanError`` with every problem in it."""
    if not isinstance(data, Mapping):
        raise PlanError((f"the plan must be a JSON object, got {kind_of(data)}",))
    problems: list[str] = []
    top = Section(data, "", problems)
    top.check_keys(PLAN_KEYS, comments=True)
    name = top.text("name")
    if name is not None and not NAME_PATTERN.fullmatch(name):
        top.problem(f"name must be a slug (lower case letters, digits, '-' and '_', at most 80), got {name!r}")
    question, target, factor = top.text("question"), top.text("target"), top.text("factor")
    settings = _settings(top.child("settings"))
    cells = _cells(top)
    passes, order_seed = top.whole("passes", minimum=1), top.whole("order_seed")
    validity = _validity(top.child("validity"))
    comparisons = _comparisons(top, cells)
    expected = top.text("expected_findings", required=False)
    if problems:
        raise PlanError(tuple(problems))
    return ExperimentPlan(
        name=name, question=question, target=target, factor=factor, settings=settings,
        cells=cells, passes=passes, order_seed=order_seed, validity=validity,
        comparisons=comparisons, expected_findings=expected,
    )


def _settings(section: Section | None) -> FixedSettings | None:
    if section is None:
        return None
    section.check_keys(SETTINGS_KEYS)
    provider = section.text("provider")
    raw_dims = section.items("dimensions")
    dims = unique_texts(raw_dims, section.place("dimensions"), section.problems) if raw_dims else None
    return FixedSettings(
        provider=provider, dimensions=dims, time_limit_s=section.whole("time_limit_s", minimum=1),
        temperature=section.number("temperature"),
        seed=section.whole("seed", required=False),
        max_output_tokens=section.whole("max_output_tokens", minimum=1, required=False),
        files_per_call=section.whole("files_per_call", minimum=1, required=False),
        n_subagents=section.whole("n_subagents", minimum=1, required=False),
        extra_args=passthrough.extra_args(section, "extra_args"),
        extra_env=passthrough.extra_env(section, "extra_env"),
    )


def _cells(top: Section) -> tuple[ModelCells, ...]:
    """``{"model": ["value", ...], ...}`` in plan order, every model and value checked."""
    section = top.child(_CELLS_KEY)
    if section is None:
        return ()
    if not section.data:
        top.problem(f"{_CELLS_KEY} must name at least one model")
        return ()
    out = []
    for model, raw in section.data.items():
        place = section.place(str(model))
        if not MODEL_PATTERN.fullmatch(str(model)):
            top.problem(f"{place}: {model!r} is not a model name (letters, digits, '.', '_', ':', '/', '-')")
            continue
        if not isinstance(raw, list) or not raw:
            top.problem(f"{place} must be a non-empty list of {_factor_name(top)} values, got {raw!r}")
            continue
        values = unique_texts(raw, place, top.problems)
        if values is None:
            continue
        bad = [v for v in values if not CELL_PATTERN.fullmatch(v)]
        if bad:
            top.problem(f"{place}: {bad!r} cannot be a cell value (letters, digits, '.', '_', '@', '-')")
            continue
        out.append(ModelCells(model=model, values=values))
    _check_run_ids_distinct(top, out)
    return tuple(out)


def _factor_name(top: Section) -> str:
    factor = top.data.get("factor")
    return factor if isinstance(factor, str) and factor.strip() else "factor"


def _check_run_ids_distinct(top: Section, cells: list[ModelCells]) -> None:
    """Two model names that differ only by ':' against '_' would share run ids and files."""
    seen: dict[str, str] = {}
    for mc in cells:
        key = run_id(mc.model, mc.values[0], 1)
        other = seen.setdefault(key, mc.model)
        if other != mc.model:
            top.problem(f"{_CELLS_KEY}: models {other!r} and {mc.model!r} would share run ids; rename one")


def _validity(section: Section | None) -> ValidityRule | None:
    if section is None:
        return None
    section.check_keys(VALIDITY_KEYS)
    exits = section.items("valid_exits")
    if exits is not None:
        bad = [e for e in exits if not is_whole(e)]
        if bad or len(set(exits)) != len(exits):
            section.problem(f"{section.place('valid_exits')} must be distinct whole exit codes, got {exits!r}")
            exits = None
    return ValidityRule(
        valid_exits=tuple(exits) if exits is not None else None,
        max_failed_files=section.whole("max_failed_files", minimum=0),
        max_files_not_reached=section.whole("max_files_not_reached", minimum=0),
        settings_as_asked=section.flag("settings_as_asked"),
    )


def _comparisons(top: Section, cells: tuple[ModelCells, ...]) -> tuple[Comparison, ...]:
    raw = top.items(_COMPARISONS_KEY, empty_ok=True)
    if raw is None:
        return ()
    grid = {mc.model: mc.values for mc in cells}
    out: list[Comparison] = []
    for i, item in enumerate(raw):
        place = f"{_COMPARISONS_KEY}[{i}]"
        if not isinstance(item, Mapping):
            top.problem(f"{place} must be an object with model, a and b, got {kind_of(item)}")
            continue
        found = _comparison(Section(item, place, top.problems), grid)
        if found is None:
            continue
        if any({c.a, c.b} == {found.a, found.b} and c.model == found.model for c in out):
            top.problem(f"{place} repeats the comparison {found.model} {found.a} against {found.b}")
            continue
        out.append(found)
    return tuple(out)


def _comparison(section: Section, grid: Mapping[str, tuple[str, ...]]) -> Comparison | None:
    section.check_keys(COMPARISON_KEYS)
    model, a, b = section.text("model"), section.text("a"), section.text("b")
    if model is None or a is None or b is None:
        return None
    if model not in grid:
        if grid:  # with no valid cells, the cells problem already says why
            section.problem(f"{section.place('model')} {model!r} has no cells; models with cells: {list(grid)}")
        return None
    missing = [v for v in (a, b) if v not in grid[model]]
    if missing:
        section.problem(f"{section.where} names {missing} for {model}, which is not in its cells {list(grid[model])}")
        return None
    if a == b:
        section.problem(f"{section.where} compares {model} {a} with itself")
        return None
    return Comparison(model=model, a=a, b=b)
