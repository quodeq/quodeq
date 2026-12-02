"""Record what a run evaluates with, next to its settings, when it starts.

Two sections of ``settings.json``, written once before the first dimension:

- ``model_identity``: what a local model server (Ollama, llama.cpp, oMLX)
  says about the run's model (``llm_bridge/model_identity``). Absent for
  CLI and cloud providers.
- ``standards``: the hash and version of each standard the run evaluates
  against (``analysis/run_standards_record``).

Both are evidence about the run: a server that cannot be asked, or a write
that fails, is logged and the run goes on.
"""
from __future__ import annotations

import argparse
import logging
from pathlib import Path

from quodeq.analysis.run_standards_record import standards_record
from quodeq.analysis.runner import RunConfig
from quodeq.cli_run_settings import record_run_settings
from quodeq.data.fs.run_settings_store import record_run_section
from quodeq.llm_bridge import get_provider_configs
from quodeq.llm_bridge.model_identity import SERVER_OMLX, model_identity, server_kind

_logger = logging.getLogger(__name__)

SECTION_MODEL_IDENTITY = "model_identity"
SECTION_STANDARDS = "standards"


def _api_key(provider: str) -> str:
    if provider != SERVER_OMLX:
        return ""
    from quodeq.llm_bridge.omlx import read_omlx_api_key  # noqa: PLC0415 -- only oMLX needs a key
    return read_omlx_api_key() or ""


def record_run_identity(config: RunConfig, run_dir: Path, *, provider: str | None, model: str | None) -> None:
    """Write the run's ``model_identity`` and ``standards`` sections."""
    try:
        record_run_section(run_dir, SECTION_STANDARDS, standards_record(config))
    except (OSError, ValueError, TypeError) as exc:
        _logger.warning("Could not record the standards of the run in %s: %s", run_dir, exc)
    if server_kind(provider) is None:
        return
    api_base = get_provider_configs().get(provider or "", {}).get("api_base")
    identity = model_identity(
        provider, config.options.ai_model or model, api_base, api_key=_api_key(provider or ""),
    )
    if identity is not None:
        record_run_section(run_dir, SECTION_MODEL_IDENTITY, identity)


def record_run_start(
    args: argparse.Namespace, config: RunConfig, run_dir: Path, *, provider: str | None, model: str | None,
) -> None:
    """Write everything ``settings.json`` knows when the run starts: settings, standards, model."""
    record_run_settings(args, config, run_dir, provider=provider, model=model)
    record_run_identity(config, run_dir, provider=provider, model=model)
