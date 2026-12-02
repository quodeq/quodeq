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

Both are evidence about the run: nothing here may stop it. Whatever goes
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
from quodeq.analysis.runner import RunConfig
from quodeq.cli_run_settings import record_run_settings
from quodeq.config.analysis_env import subagent_model_override
from quodeq.data.fs.run_settings_store import record_run_section
from quodeq.llm_bridge import get_provider_configs
from quodeq.llm_bridge.model_identity import SERVER_OMLX, model_identity, server_kind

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


def record_run_identity(config: RunConfig, run_dir: Path, *, provider: str | None, model: str | None) -> None:
    """Write the run's ``standards`` and ``model_identity`` sections; never raises."""
    _record(run_dir, SECTION_STANDARDS, lambda: standards_record(config))
    if server_kind(provider) is None:
        return

    def ask(name: str | None) -> dict[str, Any] | None:
        api_base = get_provider_configs().get(provider or "", {}).get("api_base")
        return model_identity(provider, name, api_base, api_key=_api_key(provider or ""))

    main, pool = _models(config, model)
    first = _record(run_dir, SECTION_MODEL_IDENTITY, lambda: ask(main))
    # A second model on a server that did not answer the first would only wait out the same timeout.
    if pool is not None and first is not None and first.get("reachable"):
        _record(run_dir, SECTION_SUBAGENT_MODEL_IDENTITY, lambda: ask(pool))


def record_run_start(
    args: argparse.Namespace, config: RunConfig, run_dir: Path, *, provider: str | None, model: str | None,
) -> None:
    """Write everything ``settings.json`` knows when the run starts: settings, standards, model."""
    record_run_settings(args, config, run_dir, provider=provider, model=model)
    record_run_identity(config, run_dir, provider=provider, model=model)
