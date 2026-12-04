"""Per-dimension batch context and dispatch loop for the direct API runner.

``subprocess.py``'s ``_run_api_analysis_bridge`` is the caller: it resolves
provider credentials, then hands off here to build the batch context
(``build_api_batch_context``), the shared runner config
(``build_batch_api_config``) and to dispatch the size-budgeted sub-batches
(``dispatch_api_batches``, one model call per batch via
``_dispatch_one_batch``).

This module is a leaf of ``subprocess.py``: it must never import back from
it. ``assemble_api_prompt`` is bound here rather than there, so tests that
intercept the prompt patch ``quodeq.analysis._api_batch.assemble_api_prompt``
-- ``mock.patch`` resolves where a name is used.
"""
from __future__ import annotations

import logging
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from quodeq.analysis.api_call_settings import record_call_settings
from quodeq.analysis._api_source_gathering import (
    batch_files_by_size,
    gather_api_source_files,
    run_files_per_call,
)
from quodeq.analysis._api_thinking import (
    apply_learned_thinking, reasoning_level, remember_needs_thinking, with_thinking_allowed,
)
from quodeq.analysis._api_standards_text import (
    api_prompt_char_budget,
    load_standards_text,
    standards_char_budget,
)
from quodeq.analysis._config import AnalysisConfig
from quodeq.analysis.api_prompt_assembly import ProjectBrief, assemble_api_prompt
from quodeq.config.analysis_env import (
    DEFAULT_TEMPERATURE, ai_seed, ai_seed_error, ai_temperature, ai_temperature_error, api_read_timeout_override, context_size_override,
    finding_repair_disabled, max_output_tokens_override,
)
from quodeq.context.trust_model import TrustModel, resolve_trust_model
from quodeq.core.run.files_per_call import call_file_cap
from quodeq.shared import cancellation

if TYPE_CHECKING:
    from quodeq.analysis._api_call import ApiRunnerConfig

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class _BatchContext:
    """Per-dimension inputs shared by every batch, built once by
    ``build_api_batch_context`` and reused by ``_dispatch_one_batch``.
    """

    work_dir: Path
    jsonl_file: Path
    standards_text: str
    trust_model: TrustModel | None
    source_files: list[Path]
    # The run's QUODEQ_FILES_PER_CALL, resolved once (``run_files_per_call``); None: unset.
    files_per_call: int | None = None
    # True when the files came off the dimension's queue (pool agents); the
    # single-agent run without a queue has no count limit unless one is set.
    queued: bool = True

    @property
    def file_cap(self) -> int | None:
        """The cap on every call's files; None keeps the usual batching."""
        return call_file_cap(self.files_per_call)


def _resolve_standards_text(
    cfg: AnalysisConfig, env: Mapping[str, str],
    *, overrides_loader: Callable[[Path | None], Mapping[str, dict]] | None = None,
) -> str:
    """Load the compiled standards text for the API prompt, with the
    project's own requirement overrides applied.

    *overrides_loader* defaults to the data-layer ``load_overrides_file``,
    called with the run's settings file (tests pass a fake).
    """
    if overrides_loader is None:
        # Lazy default resolution: the concrete data-layer loader is only
        # imported when no loader was injected.
        from quodeq.data.fs.standards_prefs import load_overrides_file  # noqa: PLC0415
        overrides_loader = load_overrides_file

    overrides = overrides_loader(cfg.standards_settings)
    # env is the resolved process environment (run_analysis defaults it to
    # os.environ), passed explicitly so these lookups skip os.environ itself.
    return load_standards_text(
        cfg.compiled_dir, cfg.dimension, overrides=overrides,
        max_chars=standards_char_budget(env),
    )


def build_api_batch_context(
    work_dir: Path, cfg: AnalysisConfig, env: Mapping[str, str], stream_file: Path,
    *, overrides_loader: Callable[[Path | None], Mapping[str, dict]] | None = None,
) -> _BatchContext | None:
    """Resolve the per-dimension batch inputs, or None when the queue is
    exhausted (``gather_api_source_files`` has already written the stream's
    complete marker in that case). A QUODEQ_FILES_PER_CALL that is not a file
    count raises ValueError here, before any file is taken off the queue."""
    jsonl_file = cfg.jsonl_file
    if jsonl_file is None:
        jsonl_file = Path(str(stream_file).replace(".stream", "_evidence.jsonl"))

    per_call = run_files_per_call(cfg, env)
    queued = bool(cfg.queue_path and cfg.queue_path.exists())
    source_files = gather_api_source_files(
        work_dir, cfg, jsonl_file, stream_file, file_cap=call_file_cap(per_call),
    )
    if source_files is None:
        return None

    standards_text = _resolve_standards_text(cfg, env, overrides_loader=overrides_loader)
    # Resolved once per dimension: the same declared-then-detected trust
    # model the finding sink applies, briefed here to cut out-of-scope findings.
    trust_model = resolve_trust_model(work_dir)
    return _BatchContext(work_dir, jsonl_file, standards_text, trust_model, source_files, per_call, queued)


def _dispatch_one_batch(
    batch: list[Path], ctx: _BatchContext, cfg: AnalysisConfig, api_config: ApiRunnerConfig,
    *, defer_truncated: bool = False,
) -> bool:
    """Assemble the API prompt for one size-budgeted batch and dispatch it.

    Returns True when the answer was truncated by the output budget. With
    *defer_truncated* nothing is recorded in that case and the caller sends
    the files again; otherwise the files are marked as errors.
    """
    from quodeq.analysis import _api_runner

    api_prompt = assemble_api_prompt(
        source_files=batch,
        standards_text=ctx.standards_text,
        dimension=cfg.dimension or "general",
        project=ProjectBrief(
            name=str(ctx.work_dir.name), root=ctx.work_dir, trust_model=ctx.trust_model,
        ),
    )

    # POSIX-style separators: the rest of the pipeline assumes forward
    # slashes; backslashes on Windows would break those joins.
    rel_paths = [f.relative_to(ctx.work_dir).as_posix() for f in batch]
    truncated = _api_runner.run_api_analysis(
        request=_api_runner.ApiAnalysisRequest(
            prompt=api_prompt,
            jsonl_file=ctx.jsonl_file,
            compiled_dir=cfg.compiled_dir,
            dimension=cfg.dimension,
            work_dir=ctx.work_dir,
            source_file_paths=rel_paths,
            # None run_config (legacy callers) -> the API runner skips the cache write.
            run_config=cfg.run_config,
            dim_id=cfg.dimension,
            defer_truncated=defer_truncated,
        ),
        config=api_config,
    )
    # ``is True``: only the runner's explicit answer counts as truncated.
    return truncated is True


def build_batch_api_config(
    cfg: AnalysisConfig, model: str, api_base: str, api_key: str,
    env: Mapping[str, str],
) -> ApiRunnerConfig:
    """Build the one ApiRunnerConfig shared by every batch in a dimension.

    The operator overrides are resolved here, once per dimension, from *env*
    (``run_analysis``'s resolved environment), so the per-call code in
    ``_api_call`` never reads the environment. QUODEQ_CONTEXT_SIZE only
    applies when the run did not configure a context size. AI_TEMPERATURE is
    the run's temperature, set from the evaluate request; AI_SEED its seed.
    """
    from quodeq.analysis._api_runner import ApiRunnerConfig  # noqa: PLC0415

    _refuse_unusable_sampling(cfg, env)
    temperature = ai_temperature(env)
    max_subagents = getattr(getattr(cfg.run_config, "options", None), "max_subagents", 1)
    context_size = cfg.context_size if cfg.context_size > 0 else (context_size_override(env) or 0)
    return ApiRunnerConfig(
        model=model, api_base=api_base, api_key=api_key,
        context_size=context_size, n_subagents=max(1, max_subagents),
        temperature=DEFAULT_TEMPERATURE if temperature is None else temperature,
        seed=ai_seed(env),
        max_tokens_override=max_output_tokens_override(env),
        read_timeout_s=api_read_timeout_override(env),
        reasoning_effort=reasoning_level(cfg.ai_effort),
        repair_enabled=not finding_repair_disabled(env),
        run_config=cfg.run_config,
        drop_counter=cfg.drop_counter,
    )


def _refuse_unusable_sampling(cfg: AnalysisConfig, env: Mapping[str, str]) -> None:
    """Raise ValueError when AI_TEMPERATURE or AI_SEED is set but the run's
    provider takes none, or the value is not one.

    ``quodeq evaluate`` refuses both before the run starts; this holds for
    every other way into the analysis, so a cloud API call never goes out
    with a seed or temperature its provider was never meant to get.
    """
    provider_env = {**env, "AI_CMD": cfg.ai_cmd} if cfg.ai_cmd else env
    refused = ai_temperature_error(provider_env) or ai_seed_error(provider_env)
    if refused is not None:
        raise ValueError(refused)


def _requeue_in_halves(batch: list[Path], queue: deque[list[Path]]) -> None:
    """Put a truncated *batch* back at the front of *queue* as two halves.

    The halves are split by file count, so the batch always shrinks. A
    dispatch call holds few files, so the batches behind it are left alone.
    """
    mid = len(batch) // 2
    queue.appendleft(batch[mid:])
    queue.appendleft(batch[:mid])
    _log.info(
        "Answer for %d files was cut off by the output budget -- re-sending "
        "them as %d + %d", len(batch), mid, len(batch) - mid,
    )


def dispatch_api_batches(
    ctx: _BatchContext, cfg: AnalysisConfig, api_config: ApiRunnerConfig,
    env: Mapping[str, str],
) -> None:
    """Dispatch the dimension's files as size-budgeted sub-batches, one model
    call each, stopping as soon as the run is cancelled.

    A batch whose answer is truncated by the output budget is re-sent in two
    halves, down to single files; see ``_requeue_in_halves``. A batch never
    holds more files than ``ctx.file_cap``, so neither do its halves. A single file
    that is still truncated is sent once more with thinking allowed, and when
    that answer is complete the model keeps thinking on; see ``_api_thinking``.
    An effort the user picked is never raised, so that last step only runs
    on Default. With ``cfg.adaptive_retries`` off none of this happens: a cut
    answer is recorded as a failure for its files, like any other failed call.
    """
    retries = cfg.adaptive_retries
    adaptive = retries and not cfg.ai_effort
    if adaptive:
        api_config = apply_learned_thinking(api_config)
    record_call_settings(
        cfg, api_config, env, adaptive_thinking=adaptive,
        files_per_call=ctx.files_per_call, queued=ctx.queued,
    )
    thinking_config = with_thinking_allowed(api_config) if adaptive else None
    queue = deque(batch_files_by_size(ctx.source_files, api_prompt_char_budget(env), ctx.file_cap))
    while queue:
        # A cancelled run (signal, breaker, fatal provider error) must not
        # keep burning model calls on the remaining batches.
        if cancellation.is_cancelled():
            _log.info("Cancellation requested -- stopping API batch dispatch")
            break
        batch = queue.popleft()
        can_retry = retries and (len(batch) > 1 or thinking_config is not None)
        truncated = _dispatch_one_batch(batch, ctx, cfg, api_config, defer_truncated=can_retry)
        if not (truncated and can_retry):
            continue
        if len(batch) > 1:
            _requeue_in_halves(batch, queue)
        elif not cancellation.is_cancelled():
            _log.info(
                "Answer for %s was cut off by the output budget with thinking "
                "off -- sending it once more with thinking allowed", batch[0].name,
            )
            if not _dispatch_one_batch(batch, ctx, cfg, thinking_config):
                _log.info(
                    "Model %s answers with thinking allowed -- keeping it on "
                    "for the rest of this run", thinking_config.model,
                )
                remember_needs_thinking(thinking_config)
                api_config, thinking_config = thinking_config, None
