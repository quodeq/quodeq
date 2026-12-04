"""The plan's fingerprint: SHA-256 of its canonical JSON.

A runner records the hash with the first run and compares it on every
resume, so a plan changed between runs is caught instead of mixing two
experiments in one result.

The canonical form is built here field by field, not with ``asdict``, so
renaming a dataclass field cannot change the hash by accident. Rules:

- every field of the validated plan is in it, ``question`` and
  ``expected_findings`` included. ``EXCLUDED_FROM_HASH`` names the fields
  left out because they do not change the science; it is empty for now,
  and a field only leaves the hash by being named there;
- comments in the plan file (top-level keys starting with "_") are not part
  of the validated plan, so they never reach the hash;
- ``cells`` is a list of ``[model, [values]]`` in plan order, because that
  order feeds the run order: reordering the cells is a different plan;
- ``extra_env`` is sorted by name, as the plan holds it; a temperature is a
  float, so ``1`` and ``1.0`` hash alike;
- the JSON is written with sorted keys, no spaces and ASCII only, and
  carries ``plan_format`` so a later change to these rules shows as a change.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from quodeq.core.experiment.model import ExperimentPlan

PLAN_FORMAT = 1
EXCLUDED_FROM_HASH: frozenset[str] = frozenset()  # plan fields that do not change the science: none yet


def canonical_plan(plan: ExperimentPlan) -> dict[str, Any]:
    """The plan as plain JSON data, every field named explicitly."""
    s, v = plan.settings, plan.validity
    blob: dict[str, Any] = {
        "plan_format": PLAN_FORMAT,
        "name": plan.name,
        "question": plan.question,
        "target": plan.target,
        "factor": plan.factor,
        "settings": {
            "provider": s.provider, "dimensions": list(s.dimensions), "time_limit_s": s.time_limit_s,
            "temperature": s.temperature, "seed": s.seed, "max_output_tokens": s.max_output_tokens,
            "files_per_call": s.files_per_call, "n_subagents": s.n_subagents,
            "extra_args": list(s.extra_args), "extra_env": [list(pair) for pair in s.extra_env],
        },
        "cells": [[mc.model, list(mc.values)] for mc in plan.cells],
        "passes": plan.passes,
        "order_seed": plan.order_seed,
        "validity": {
            "valid_exits": list(v.valid_exits), "max_failed_files": v.max_failed_files,
            "max_files_not_reached": v.max_files_not_reached, "settings_as_asked": v.settings_as_asked,
        },
        "comparisons": [{"model": c.model, "a": c.a, "b": c.b} for c in plan.comparisons],
        "expected_findings": plan.expected_findings,
    }
    return {k: val for k, val in blob.items() if k not in EXCLUDED_FROM_HASH}


def plan_hash(plan: ExperimentPlan) -> str:
    """The SHA-256 hex digest (64 characters) of the plan's canonical JSON."""
    text = json.dumps(canonical_plan(plan), sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("ascii")).hexdigest()
