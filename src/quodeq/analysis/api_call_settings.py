"""Record what a dimension's model calls actually send in the run's ``settings.json``.

Built from the same request the calls send (``_api_call.request_shape``), so
the record shows the resolved values (output cap, thinking knobs, read
timeout) and not the ones asked for. Never the prompt, never the key.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from quodeq.analysis._api_call import ApiRunnerConfig, request_shape
from quodeq.analysis._api_standards_text import api_prompt_char_budget
from quodeq.analysis._config import AnalysisConfig
from quodeq.analysis.file_order import FILE_ORDER
from quodeq.config.analysis_env import (
    ai_temperature, api_read_timeout_override, context_size_override, max_output_tokens_override,
)
from quodeq.core.run.files_per_call import call_file_limit
from quodeq.core.run.settings import SOURCE_ENV, redact_api_base, value_source
from quodeq.data.fs.run_settings_store import record_api_settings

__all__ = ["ApiRunnerConfig", "call_settings", "record_call_settings"]

# How the files of a dimension reach the model, in the record's words.
BATCHING_MODE = "size_budgeted"
TRUNCATED_RETRY = "halves_then_thinking"
# With an effort the user picked, thinking is never raised for a cut answer.
TRUNCATED_RETRY_PINNED = "halves"
# Adaptive retries off (``--research``): a cut answer is a failure for its files.
TRUNCATED_RETRY_NONE = "none"


def _truncated_retry(*, adaptive_thinking: bool, truncated_retry: bool) -> str:
    if not truncated_retry:
        return TRUNCATED_RETRY_NONE
    return TRUNCATED_RETRY if adaptive_thinking else TRUNCATED_RETRY_PINNED


def call_settings(
    api_config: ApiRunnerConfig, env: Mapping[str, str], *, adaptive_thinking: bool = True,
    truncated_retry: bool = True,
) -> dict[str, Any]:
    """The call settings of *api_config*, resolved as the calls send them.

    *adaptive_thinking* is False when the run asked for an effort, so a cut
    answer is never re-sent with thinking raised. *truncated_retry* is False
    when the run turned adaptive retries off, so a cut answer is not re-sent at all.
    """
    kwargs, read_timeout_s = request_shape(api_config)
    extra = kwargs.get("extra_body", {})
    settings: dict[str, Any] = {
        "model": kwargs["model"],
        "api_base": redact_api_base(api_config.api_base),
        "temperature": kwargs["temperature"],
        "seed": kwargs.get("seed"),
        "max_tokens": kwargs.get("max_tokens"),
        "reasoning_effort": extra.get("reasoning_effort"),
        "enable_thinking": extra.get("chat_template_kwargs", {}).get("enable_thinking"),
        "context_size": extra.get("num_ctx"),
        "json_mode": "response_format" in kwargs,
        "read_timeout_s": read_timeout_s,
        "n_subagents": api_config.n_subagents,
        "batching": BATCHING_MODE,
        "batch_prompt_chars": api_prompt_char_budget(env),
        "truncated_retry": _truncated_retry(adaptive_thinking=adaptive_thinking, truncated_retry=truncated_retry),
        "finding_repair": api_config.repair_enabled,
        "sources": {
            "temperature": value_source(flag=False, env=ai_temperature(env) is not None),
            "max_tokens": value_source(flag=False, env=max_output_tokens_override(env) is not None),
            "read_timeout_s": value_source(flag=False, env=api_read_timeout_override(env) is not None),
            "context_size": value_source(flag=False, env=context_size_override(env) is not None),
        },
    }
    if api_config.seed is not None:
        # A seed has no default: its source is env, or it is absent.
        settings["sources"]["seed"] = SOURCE_ENV
    return settings


def record_call_settings(
    cfg: AnalysisConfig, api_config: ApiRunnerConfig, env: Mapping[str, str], *,
    adaptive_thinking: bool = True, files_per_call: int | None = None, queued: bool = True,
) -> None:
    """Add *api_config*'s call settings to the run's record; a run without a run dir has none.

    *files_per_call* is the run's QUODEQ_FILES_PER_CALL as the batching
    resolved it (None: unset); *queued* is False for the single-agent run
    whose files did not come off a queue. A cut answer is re-sent only when
    ``cfg.adaptive_retries`` is on.
    """
    run_dir = getattr(cfg.run_config, "run_dir", None)
    if run_dir is None:
        return
    settings = call_settings(
        api_config, env, adaptive_thinking=adaptive_thinking, truncated_retry=getattr(cfg, "adaptive_retries", True))
    # How the files were queued, so a reader knows which files shared a call.
    settings["file_order"] = FILE_ORDER
    # The most files one call carries, the re-sent halves of a cut answer
    # included; None: no count limit, only the size budget (no queue).
    settings["files_per_call"] = call_file_limit(files_per_call, queued=queued)
    settings["sources"]["files_per_call"] = value_source(flag=False, env=files_per_call is not None)
    # The fact, not the option: True only when the previous run's violations
    # scored a queued file (no previous run, or no queue, records False).
    ranked = getattr(cfg.run_config, "previous_run_ranked", None)
    settings["file_order_previous_run"] = bool(
        isinstance(ranked, dict) and ranked.get(cfg.dimension))
    if cfg.context_size > 0:
        # The provider's own setting wins over QUODEQ_CONTEXT_SIZE.
        settings["sources"]["context_size"] = "provider"
    record_api_settings(run_dir, cfg.dimension, settings)
