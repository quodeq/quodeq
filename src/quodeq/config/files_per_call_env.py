"""The run's QUODEQ_FILES_PER_CALL, read from the environment.

Kept beside ``analysis_env`` (which holds the other run settings such as
AI_TEMPERATURE and AI_SEED) in the same shape: a reader that raises on a
value it cannot use, and a check the CLI runs first. The rules are
``core.run.files_per_call``.
"""
from __future__ import annotations

from collections.abc import Mapping

from quodeq.core.run import files_per_call as _rule
from quodeq.shared.env_resolve import resolve_env
from quodeq.shared.utils import get_ai_cmd

FILES_PER_CALL_ENV = "QUODEQ_FILES_PER_CALL"


def files_per_call(env: Mapping[str, str] | None = None) -> int | None:
    """Return the run's QUODEQ_FILES_PER_CALL, or None when it is unset or blank.

    None keeps the batching as it was. A set value that is not a file count
    raises ValueError: a run must never quietly batch files the operator
    asked to send alone. The CLI checks first (``files_per_call_error``) and
    exits with a usage error.
    """
    raw = resolve_env(env).get(FILES_PER_CALL_ENV, "").strip()
    if not raw:
        return None
    value = _rule.parse_files_per_call(raw)
    if value is None:
        raise ValueError(_not_a_count(raw))
    return value


def _not_a_count(raw: str) -> str:
    return (
        f"{FILES_PER_CALL_ENV}={raw!r} is not a file count. Set {_rule.range_text()}, "
        "or unset it to keep the usual batching."
    )


def files_per_call_error(env: Mapping[str, str] | None = None, *, provider_type: str | None) -> str | None:
    """Why the QUODEQ_FILES_PER_CALL that is set cannot be used by the run's
    provider (of *provider_type*), or None when it is unset, blank or valid."""
    environ = resolve_env(env)
    raw = environ.get(FILES_PER_CALL_ENV, "").strip()
    if not raw:
        return None
    if not _rule.takes_files_per_call(provider_type):
        provider = get_ai_cmd(dict(environ))
        return (
            f"{FILES_PER_CALL_ENV} is set, but {provider} is a CLI agent, which takes its "
            "files through its own queue tool. Only the API providers (local model servers "
            "and cloud APIs) take it. Unset it for this provider."
        )
    return None if _rule.parse_files_per_call(raw) is not None else _not_a_count(raw)
