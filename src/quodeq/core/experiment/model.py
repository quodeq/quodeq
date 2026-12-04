"""The experiment plan as data: what one experiment asks, holds fixed and compares.

Every type here is frozen. A plan is built only by ``parse_plan``, which
either returns a complete plan or raises ``PlanError`` with every problem it
found, so a half-valid plan never reaches the runner.
"""
from __future__ import annotations

from dataclasses import dataclass


class PlanError(ValueError):
    """The plan cannot be used. ``problems`` lists every reason, one per line."""

    def __init__(self, problems: tuple[str, ...]) -> None:
        self.problems = problems
        noun = "problem" if len(problems) == 1 else "problems"
        super().__init__(f"the experiment plan has {len(problems)} {noun}:\n  - " + "\n  - ".join(problems))


@dataclass(frozen=True, slots=True)
class FixedSettings:
    """What every run of the experiment is given, whatever its cell.

    Names follow the run's own ``settings.json`` (``seed`` is the model's
    sampling seed, not the run order seed). None means "not set": the run
    goes out with the build's default, which the run records.
    """

    provider: str
    dimensions: tuple[str, ...]
    time_limit_s: int
    temperature: float | None = None
    seed: int | None = None
    max_output_tokens: int | None = None
    files_per_call: int | None = None
    n_subagents: int | None = None
    extra_args: tuple[str, ...] = ()
    extra_env: tuple[tuple[str, str], ...] = ()  # (name, value) pairs, sorted by name


@dataclass(frozen=True, slots=True)
class ModelCells:
    """One model and the values of the varied factor it is run at, in plan order."""

    model: str
    values: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ValidityRule:
    """The pre-registered rule a run must meet to be counted.

    A run is valid when its exit code is one of ``valid_exits``, the model
    failed at most ``max_failed_files`` files, at most
    ``max_files_not_reached`` files were never reached (0: every file was
    reached) and, when ``settings_as_asked`` is set, the settings the run
    recorded are the ones its cell asked for.
    """

    valid_exits: tuple[int, ...]
    max_failed_files: int
    max_files_not_reached: int
    settings_as_asked: bool


@dataclass(frozen=True, slots=True)
class Comparison:
    """A planned comparison between two cells of one model: ``a`` against ``b``."""

    model: str
    a: str
    b: str


@dataclass(frozen=True, slots=True)
class ExperimentPlan:
    """A validated experiment plan. ``cells`` and ``comparisons`` keep plan order."""

    name: str
    question: str
    target: str
    factor: str
    settings: FixedSettings
    cells: tuple[ModelCells, ...]
    passes: int
    order_seed: int
    validity: ValidityRule
    comparisons: tuple[Comparison, ...] = ()
    expected_findings: str | None = None


@dataclass(frozen=True, slots=True)
class PlannedRun:
    """One run of the expanded plan: a cell in a pass, at a place in the order.

    ``order`` counts from 1 over the whole experiment. ``run_id`` is stable:
    the same model, cell and pass always give the same id.
    """

    order: int
    pass_no: int
    model: str
    cell: str
    run_id: str

    def __post_init__(self) -> None:
        if self.order < 1 or self.pass_no < 1:
            raise ValueError(f"order and pass_no count from 1, got order {self.order}, pass {self.pass_no}")
