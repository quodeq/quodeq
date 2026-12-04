"""Record what a run evaluates with, next to its settings, when it starts.

Two sections of ``settings.json``, written once before the first dimension:

- ``model_identity``: what a local model server (Ollama, llama.cpp, oMLX)
  says about the run's model (``llm_bridge/model_identity``). When the file
  pool resolves a different model (``SUBAGENT_MODEL`` or
  ``QUODEQ_SUBAGENT_MODEL``), ``subagent_model_identity`` holds the same for
  that one. Absent for CLI and cloud providers. To be replaced by the run's
  resolved model list once ``core/run/run_models`` lands.
- ``standards``: the hash and version of each standard the run evaluates
  against (``analysis/run_standards_record``).

Both are evidence about the run: nothing here may stop it, except under
``--research``, where a local model server that cannot say which model it
serves stops the run before its first call (``record_run_start``). Whatever goes
wrong is logged and recorded as ``{"reachable": false, "errors": [...]}``
or ``{"unavailable": "<reason>"}``, and the run goes on.
"""
from __future__ import annotations

import argparse
import http.client
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from quodeq.analysis.run_standards_record import standards_record
from quodeq.analysis.runner import EvaluationError, RunConfig
from quodeq.cli_dry_run import is_dry_run
from quodeq.cli_research import is_research
from quodeq.cli_run_settings import record_run_settings
from quodeq.core.run.research import RESEARCH_FLAG, identity_problem
from quodeq.config.analysis_env import subagent_model_override
from quodeq.data.fs.run_settings_store import record_run_section
from quodeq.llm_bridge import get_provider_configs
from quodeq.llm_bridge.model_identity import SERVER_OMLX, model_identity, server_kind
from quodeq.shared.logging import log_warning

_logger = logging.getLogger(__name__)

SECTION_MODEL_IDENTITY = "model_identity"
SECTION_SUBAGENT_MODEL_IDENTITY = "subagent_model_identity"
SECTION_STANDARDS = "standards"

# What asking a server, reading the standards or writing the record can
# raise: I/O and HTTP failures, unreadable answers, missing or mistyped
# fields. None of it may stop the run.
_RECORD_ERRORS = (
    OSError, http.client.HTTPException, ValueError, TypeError, LookupError, AttributeError, RuntimeError,
    ArithmeticError,
)


def _api_key(provider: str) -> str:
    if provider != SERVER_OMLX:
        return ""
    from quodeq.llm_bridge.omlx import read_omlx_api_key  # noqa: PLC0415 -- only oMLX needs a key
    return read_omlx_api_key() or ""


def _unavailable(exc: BaseException) -> dict[str, str]:
    return {"unavailable": f"{type(exc).__name__}: {str(exc)[:200]}"}


def _record(run_dir: Path, key: str, build: Callable[[], dict[str, Any] | None]) -> dict[str, Any] | None:
    """Write *build*'s section; any failure is logged and recorded, never raised."""
    try:
        value = build()
    except _RECORD_ERRORS as exc:
        _logger.warning("Could not record %s for the run in %s: %s", key, run_dir, exc)
        value = _unavailable(exc)
    if value is None:
        return None
    try:
        record_run_section(run_dir, key, value)
    except _RECORD_ERRORS as exc:
        _logger.warning("Could not write %s for the run in %s: %s", key, run_dir, exc)
    return value


def _models(config: RunConfig, model: str | None) -> tuple[str | None, str | None]:
    """The run's model and, when the file pool would call another one, that one."""
    main = config.options.ai_model or model
    pool = config.options.subagent_model or subagent_model_override() or main
    return main, (pool if pool != main else None)


# Each model the run calls, with its identity as recorded (None: not recorded).
ModelIdentities = list[tuple[str | None, "dict[str, Any] | None"]]


def record_run_identity(
    config: RunConfig, run_dir: Path, *, provider: str | None, model: str | None,
) -> ModelIdentities:
    """Write the run's ``standards`` and ``model_identity`` sections; never raises.

    Returns the run's model and, when the file pool calls another one, that
    model too, each with its identity as recorded. Empty for a provider that
    is not a local model server. A pool model on a server that did not
    answer for the run's model is not asked, and has None.
    """
    _record(run_dir, SECTION_STANDARDS, lambda: standards_record(config))
    if server_kind(provider) is None:
        return []

    def ask(name: str | None) -> dict[str, Any] | None:
        api_base = get_provider_configs().get(provider or "", {}).get("api_base")
        return model_identity(provider, name, api_base, api_key=_api_key(provider or ""))

    main, pool = _models(config, model)
    first = _record(run_dir, SECTION_MODEL_IDENTITY, lambda: ask(main))
    identities: ModelIdentities = [(main, first)]
    if pool is not None:
        # A second model on a server that did not answer the first would only wait out the same timeout.
        reachable = first is not None and bool(first.get("reachable"))
        second = _record(run_dir, SECTION_SUBAGENT_MODEL_IDENTITY, lambda: ask(pool)) if reachable else None
        identities.append((pool, second))
    return identities


def _refuse_unknown_model(args: argparse.Namespace, identities: ModelIdentities) -> None:
    """Under ``--research``, stop a run when its server cannot say which model answers.

    Every model the run calls is checked: its own and the file pool's. A
    dry run calls no model, so it only warns.
    """
    for name, identity in identities:
        problem = identity_problem(identity)
        if problem is None:
            continue
        message = f"{RESEARCH_FLAG} needs the identity of model {name!r} from its server, and {problem}."
        if is_dry_run(args):
            log_warning(f"{message} A real run would not start.")
            continue
        raise EvaluationError(f"Could not start: {message}")


def record_run_start(
    args: argparse.Namespace, config: RunConfig, run_dir: Path, *, provider: str | None, model: str | None,
) -> None:
    """Write everything ``settings.json`` knows when the run starts: settings, standards, model.

    Under ``--research`` a local model server that cannot say which model
    it serves stops the run here, before its first model call.
    """
    record_run_settings(args, config, run_dir, provider=provider, model=model)
    identities = record_run_identity(config, run_dir, provider=provider, model=model)
    if is_research(args):
        _refuse_unknown_model(args, identities)
