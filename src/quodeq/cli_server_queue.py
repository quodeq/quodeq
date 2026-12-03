"""Wire ``quodeq evaluate`` to the machine-wide model-server queue.

A run on a local model server (Ollama, oMLX, llama.cpp, or any API provider
at a loopback address) waits for its turn before it starts, so two quodeq
evaluations never share the server. Manual runs (the default) go before
automated ones (``--queue-class automated`` / ``QUODEQ_QUEUE_CLASS``, for
CI); an automated run steps aside between model calls when a manual run
waits. ``--exclusive`` / ``QUODEQ_EXCLUSIVE=1`` is for
experiments: the run waits for everyone already in line, and everyone who
comes after waits for it. ``--queue-timeout`` / ``QUODEQ_QUEUE_TIMEOUT``
bounds the wait before the start (0 = no limit); a run that gives up exits 1,
"could not start".

While the run waits (to start, or aside for a manual run) its status.json
carries a ``queue_wait`` block and the job stream a ``queue_wait`` marker,
so the dashboard can show it as queued. What the queue did lands in
``settings.json`` under ``queue`` when the run ends. Programs that are not
quodeq (an open ``ollama run``, another app) are outside the queue and can
still use the server.
"""
from __future__ import annotations

import argparse
import logging
import math
import os
import time
import uuid
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from quodeq._cli_env import cli_environ
from quodeq.analysis.provider_cache import get_provider_configs
from quodeq.analysis.runner_markers import emit_marker
from quodeq.analysis.runner import EvaluationError
from quodeq.analysis.server_turn import ServerTurnGate, install_server_gate
from quodeq.core.run.exit_code import RunExitCode
from quodeq.core.run.queue_wait import QueueWait, queue_wait_to_dict
from quodeq.core.run.server_queue import QueueClass, QueueRequest
from quodeq.core.types.provider import Provider
from quodeq.core.run.server_queue_policy import (
    QUEUE_SETTINGS_KEY, QueueOutcome, QueueStats, is_queued_server, parse_queue_class, queue_settings,
    server_key,
)
from quodeq.data.fs.run_settings_store import record_run_section
from quodeq.data.fs.server_queue_store import ServerQueueFile, default_queue_dir
from quodeq.llm_bridge import load_ollama_model
from quodeq.services.model_server_queue import LeaseSinks, ServerLease, ServerQueueTimeout
from quodeq.shared.constants import CC_PHASE_QUEUE_WAIT, ENV_TRUTHY
from quodeq.shared import cancellation
from quodeq.shared.log_sink import LoggerSink
from quodeq.shared.utils import get_ai_model

_logger = logging.getLogger(__name__)

ENV_QUEUE_CLASS = "QUODEQ_QUEUE_CLASS"
ENV_EXCLUSIVE = "QUODEQ_EXCLUSIVE"
ENV_QUEUE_TIMEOUT = "QUODEQ_QUEUE_TIMEOUT"
ENV_WARM_MODEL = "QUODEQ_WARM_MODEL"
_EXCLUSIVE_ON = frozenset({ENV_TRUTHY, "true", "yes", "on"})
_EXCLUSIVE_OFF = frozenset({"", "0", "false", "no", "off"})
DEFAULT_QUEUE_TIMEOUT_S = 6 * 60 * 60
"""A waiting run gives up after six hours unless told otherwise; 0 means no limit."""


class QueueOptionsError(EvaluationError):
    """Queue options that are not values, found when the run starts: exit 2 like a bad flag."""

    exit_code = RunExitCode.BAD_ARGUMENTS


@dataclass(frozen=True, slots=True)
class QueueOptions:
    """How this run asks for the server."""

    queue_class: QueueClass
    exclusive: bool
    timeout_s: float | None


def _timeout(args: argparse.Namespace, environ: Mapping[str, str]) -> float | None:
    raw = getattr(args, "queue_timeout", None)
    if raw is None:
        raw = environ.get(ENV_QUEUE_TIMEOUT)
    try:
        seconds = DEFAULT_QUEUE_TIMEOUT_S if raw is None else float(raw)
    except ValueError:
        raise ValueError(f"{ENV_QUEUE_TIMEOUT}={raw!r} is not a number of seconds") from None
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError(f"the queue timeout must be 0 or more seconds, got {raw}")
    return None if seconds == 0 else seconds


def resolve_queue_options(args: argparse.Namespace, env: Mapping[str, str] | None = None) -> QueueOptions:
    """The run's queue options from flags, then environment, then defaults.

    Raises ValueError on a value that is not one, so a typo in CI fails the
    run instead of quietly running it as a manual run that never yields.
    """
    environ = cli_environ(env)
    raw_class = getattr(args, "queue_class", None) or environ.get(ENV_QUEUE_CLASS)
    queue_class = QueueClass.MANUAL if not raw_class else parse_queue_class(raw_class)
    if queue_class is None:
        raise ValueError(
            f"{ENV_QUEUE_CLASS}={raw_class!r} is not a queue class; use "
            f"{QueueClass.MANUAL} or {QueueClass.AUTOMATED}"
        )
    raw_exclusive = environ.get(ENV_EXCLUSIVE, "")
    flag = raw_exclusive.strip().lower()
    if flag not in _EXCLUSIVE_ON | _EXCLUSIVE_OFF:
        raise ValueError(f"{ENV_EXCLUSIVE}={raw_exclusive!r} is not on or off; use 1 or 0")
    exclusive = bool(getattr(args, "exclusive", False)) or flag in _EXCLUSIVE_ON
    return QueueOptions(queue_class=queue_class, exclusive=exclusive, timeout_s=_timeout(args, environ))


def queue_args_error(args: argparse.Namespace) -> str | None:
    """The message for unusable queue options, or None when they are fine."""
    try:
        resolve_queue_options(args)
    except ValueError as exc:
        return f"Error: {exc}"
    return None


def queued_server_key(provider: str | None) -> str | None:
    """The queue key of *provider*'s server, or None when its runs are not queued."""
    cfg = get_provider_configs().get(provider or "", {})
    api_base = cfg.get("api_base")
    if not is_queued_server(cfg.get("type"), provider, api_base):
        return None
    return server_key(api_base)


def _warm_model(provider: str | None, stats: QueueStats) -> None:
    """With ``QUODEQ_WARM_MODEL=1``, load the run's Ollama model now that the run holds the server.

    For CI: a cold load can outlast one call's read timeout. Done here, the
    load never lands under another run; its seconds go in the record.
    """
    if provider != Provider.OLLAMA or cli_environ().get(ENV_WARM_MODEL) != ENV_TRUTHY:
        return
    cfg = get_provider_configs().get(provider, {})
    model = get_ai_model() or cfg.get("model")
    if model and cfg.get("api_base"):
        stats.model_load_s = load_ollama_model(cfg["api_base"], model)


def _stop_waiting(config: object) -> Callable[[], bool]:
    """When a stepped-aside run stops waiting: a cancel, or the run's current deadline passed."""

    def stop() -> bool:
        deadline_at = getattr(getattr(config, "options", None), "deadline_at", None)
        out_of_time = isinstance(deadline_at, (int, float)) and time.monotonic() >= deadline_at
        return cancellation.is_cancelled() or out_of_time

    return stop


WaitSink = Callable[[QueueWait | None], None]


def _show_wait(on_wait: WaitSink | None) -> WaitSink:
    """Publish a wait to the run's status (*on_wait*) and to the job's marker stream."""

    def show(wait: QueueWait | None) -> None:
        if on_wait is not None:
            on_wait(wait)
        emit_marker(CC_PHASE_QUEUE_WAIT, wait=None if wait is None else queue_wait_to_dict(wait))

    return show


@contextmanager
def model_server_turn(
    args: argparse.Namespace, run_dir: Path, provider: str | None, config: object = None, *,
    queue_dir: Path | None = None, on_wait: WaitSink | None = None,
) -> Iterator[QueueStats | None]:
    """Hold the run's turn on the model server for the block (None when the run is not queued).

    Waits before the block starts; an automated run may step aside inside
    it. Each change in its place in line goes to *on_wait* (None once it
    holds the server). Raises EvaluationError when the wait times out or the line cannot be
    used (exit 1, "could not start").
    """
    key = None if getattr(args, "dry_run", False) else queued_server_key(provider)
    if key is None:
        yield None
        return
    try:
        options = resolve_queue_options(args)
    except ValueError as exc:  # an entry point that skipped _check_evaluate_args
        raise QueueOptionsError(f"Error: {exc}") from exc
    stats = QueueStats(server=key, queue_class=options.queue_class, exclusive=options.exclusive)
    request = QueueRequest(
        token=uuid.uuid4().hex, pid=os.getpid(), queue_class=options.queue_class,
        exclusive=options.exclusive, label=f"run {run_dir.name}",
    )
    log = LoggerSink(_logger)
    sinks = LeaseSinks(log=log, on_wait=_show_wait(on_wait))
    lease = ServerLease(ServerQueueFile(queue_dir or default_queue_dir(), key), request, stats, sinks=sinks)
    try:
        lease.wait_turn(options.timeout_s)
    except ServerQueueTimeout as exc:
        stats.outcome = QueueOutcome.TIMED_OUT
        record_run_section(run_dir, QUEUE_SETTINGS_KEY, queue_settings(stats))
        raise EvaluationError(str(exc)) from exc
    except OSError as exc:  # unreadable or locked-out line, ServerQueueUnavailable included
        lease.release()
        stats.outcome = QueueOutcome.UNAVAILABLE
        record_run_section(run_dir, QUEUE_SETTINGS_KEY, queue_settings(stats))
        raise EvaluationError(f"Could not start: {exc}") from exc
    except BaseException:
        lease.release()  # Ctrl+C or a kill while waiting: leave the line now
        raise
    steps_aside = options.queue_class == QueueClass.AUTOMATED and not options.exclusive
    if steps_aside:
        install_server_gate(ServerTurnGate(lease, log, stop=_stop_waiting(config)))
    try:
        _warm_model(provider, stats)
        yield stats
    finally:
        if steps_aside:
            install_server_gate(None)
        lease.release()
        record_run_section(run_dir, QUEUE_SETTINGS_KEY, queue_settings(stats))
