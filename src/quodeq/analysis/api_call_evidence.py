"""What a model call says about itself, for its line in the call log.

A call that errors or times out still took time and may have been billed
tokens, and the kind of failure matters when reading a run back: a read
timeout (the server took too long to answer) is a different story from a
refused connection or a 500 (``call_error``, ``error_usage``). Requires
the ``quodeq[api]`` extra.

An answer cut by the output cap (``finish_reason == "length"``) keeps its
raw text and, when the server returns it apart from the answer, its
thinking text (``reasoning`` on Ollama's /v1, ``reasoning_content`` on
llama.cpp and vLLM), so a loop can be told from a long answer
(``cut_answer``). Nothing of the prompt. ``cut_answer_log`` stores it,
secret-redacted and bounded.
"""
from __future__ import annotations

import time
from collections.abc import Mapping
from typing import Any

import httpx
import openai

from quodeq.analysis._api_response import CallOutcome, repair_snippetless

_TOKEN_KEYS = ("prompt_tokens", "completion_tokens", "total_tokens")
_MAX_CAUSES = 5  # SDK error -> transport error -> socket error is three deep
FINISH_REASON_LENGTH = "length"
_REASONING_FIELDS = ("reasoning_content", "reasoning")


def _causes(exc: BaseException) -> list[BaseException]:
    """*exc* and the exceptions it was raised from, nearest first (bounded)."""
    chain: list[BaseException] = []
    current: BaseException | None = exc
    while current is not None and current not in chain and len(chain) < _MAX_CAUSES:
        chain.append(current)
        current = current.__cause__ or current.__context__
    return chain


_SERVER_ERROR_MIN = 500  # an HTTP status from here up: the server failed to answer


def _no_answer(chain: list[BaseException], status: object) -> bool:
    """True when the server was not reached or did not answer.

    A refused or reset connection, a DNS failure or a timeout (connect or
    read) raise transport errors; a 5xx is the server failing. A 4xx (a
    context overflow, say) is an answer, and so is a cut one.
    """
    if any(isinstance(e, (openai.APIConnectionError, httpx.TransportError)) for e in chain):
        return True
    return isinstance(status, int) and status >= _SERVER_ERROR_MIN


def call_error(exc: BaseException) -> dict[str, Any]:
    """``class``, ``timeout``, ``read_timeout``, ``no_answer`` and the HTTP status of a failed call.

    The SDK wraps the transport error (``APITimeoutError`` around
    ``httpx.ReadTimeout``), and a fatal provider error wraps the SDK one, so
    the whole cause chain is looked at. ``no_answer`` is ``_no_answer``.
    """
    chain = _causes(exc)
    sdk = next((e for e in chain if isinstance(e, openai.OpenAIError)), None)
    timeout = any(isinstance(e, (httpx.TimeoutException, openai.APITimeoutError)) for e in chain)
    info: dict[str, Any] = {
        "class": type(sdk or exc).__name__,
        "timeout": timeout,
        "read_timeout": any(isinstance(e, httpx.ReadTimeout) for e in chain),
    }
    status = getattr(sdk, "status_code", None)
    info["no_answer"] = _no_answer(chain, status)
    if isinstance(status, int):
        info["status_code"] = status
    return info


def error_usage(exc: BaseException) -> dict[str, int] | None:
    """Token counts an error body reported, None when it reported none."""
    for err in _causes(exc):
        body = getattr(err, "body", None)
        usage = body.get("usage") if isinstance(body, Mapping) else None
        if isinstance(usage, Mapping):
            counts = {k: usage[k] for k in _TOKEN_KEYS if isinstance(usage.get(k), int) and not isinstance(usage.get(k), bool)}
            if counts:
                return counts
    return None


def failed_call(exc: BaseException, start: float) -> CallOutcome:
    """The outcome of a call that raised *exc*, started at monotonic *start*."""
    return CallOutcome(
        [], was_lossy=True, duration_s=round(time.monotonic() - start, 3),
        usage=error_usage(exc), error=call_error(exc),
    )


class RepairReask:
    """The snippet repair re-ask (``repair_snippetless``) that keeps what it cost.

    After a call, ``record`` holds its ``duration_s`` and the raw ``usage`` of
    its response (None when it failed), so the call line can count the repair
    in its tokens as its duration already does.
    """

    def __init__(self, client: openai.OpenAI, create_kwargs: dict, model: str) -> None:
        self._client, self._create_kwargs, self._model = client, create_kwargs, model
        self.record: dict[str, Any] | None = None

    def __call__(self, repairable: list[dict]) -> list[dict]:
        """The findings the re-ask recovered; its time and usage go to ``record``."""
        start = time.monotonic()
        usage: list[object] = []
        found = repair_snippetless(self._client, self._create_kwargs, self._model, repairable, usage_sink=usage)
        self.record = {"duration_s": round(time.monotonic() - start, 3), "usage": usage[0] if usage else None}
        return found


def _reasoning_text(message: Any) -> str:
    extra = getattr(message, "model_extra", None)
    for name in _REASONING_FIELDS:
        value = getattr(message, name, None)
        if not isinstance(value, str) and isinstance(extra, dict):
            value = extra.get(name)
        if isinstance(value, str) and value:
            return value
    return ""


def cut_answer(choice: Any, finish_reason: str | None) -> dict[str, str] | None:
    """``{"text", "reasoning"}`` of a cut answer's *choice*, None when it was not cut."""
    if finish_reason != FINISH_REASON_LENGTH or choice is None:
        return None
    message = getattr(choice, "message", None)
    text = getattr(message, "content", None)
    return {"text": text if isinstance(text, str) else "", "reasoning": _reasoning_text(message)}
