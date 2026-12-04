"""Plan dicts shared by the experiment tests."""
from __future__ import annotations

import copy
from typing import Any

QWEN = "qwen3.8:27b-mlx"
GEMMA = "gemma4:26b-mlx"

# Experiment 006a (reasoning effort, qwen3.8 thinking off against low, 200
# OWASP Benchmark cases, 3 passes) written as a plan. Runner details of the
# original definition (build path, output folder, model server, timeouts,
# time estimates) are not part of a plan.
EXPERIMENT_006A: dict[str, Any] = {
    "_comment": "Experiment 006, part A: qwen3.8 with thinking off against low, 200 cases, 3 passes.",
    "name": "006a-qwen-effort-200",
    "question": "Does low reasoning effort find more of the 200 real cases than thinking off on qwen3.8?",
    "target": "~/quodeq/repos/BenchmarkJava-200",
    "factor": "effort",
    "settings": {
        "provider": "ollama",
        "dimensions": ["security"],
        "time_limit_s": 21600,
        "max_output_tokens": 16384,
        "n_subagents": 1,
        "extra_args": ["--exclusive", "--queue-timeout", "14400"],
        "extra_env": {},
    },
    "cells": {QWEN: ["none", "low"]},
    "passes": 3,
    "order_seed": 20261204,
    "validity": {
        "valid_exits": [0, 5],
        "max_failed_files": 20,
        "max_files_not_reached": 0,
        "settings_as_asked": True,
    },
    "comparisons": [{"model": QWEN, "a": "none", "b": "low"}],
}


def plan_dict(**changes: Any) -> dict[str, Any]:
    """A deep copy of the 006a plan with top-level keys replaced (None removes the key)."""
    data = copy.deepcopy(EXPERIMENT_006A)
    for key, value in changes.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    return data


def with_section(section: str, **changes: Any) -> dict[str, Any]:
    """A deep copy of the 006a plan with keys of one nested object replaced (None removes the key)."""
    data = plan_dict()
    for key, value in changes.items():
        if value is None:
            data[section].pop(key, None)
        else:
            data[section][key] = value
    return data
