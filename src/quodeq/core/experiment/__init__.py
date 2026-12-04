"""Experiment plans: one question, the settings held fixed, one factor varied per model.

A plan is data (``parse_plan`` reads it from a dict loaded from JSON), has a
fingerprint (``plan_hash``) so a plan changed after the first run is caught,
and expands into its ordered runs (``expand_runs``). Running them is not this
package's job: everything here is pure, with no I/O and no environment reads.
"""
from __future__ import annotations

from quodeq.core.experiment.digest import canonical_plan, plan_hash
from quodeq.core.experiment.model import (
    Comparison, ExperimentPlan, FixedSettings, ModelCells, PlanError, PlannedRun, ValidityRule,
)
from quodeq.core.experiment.order import expand_runs, run_id
from quodeq.core.experiment.parse import parse_plan

__all__ = [
    "Comparison",
    "ExperimentPlan",
    "FixedSettings",
    "ModelCells",
    "PlanError",
    "PlannedRun",
    "ValidityRule",
    "canonical_plan",
    "expand_runs",
    "parse_plan",
    "plan_hash",
    "run_id",
]
