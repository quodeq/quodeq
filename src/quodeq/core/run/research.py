"""The research profile: what ``quodeq evaluate --research`` fixes for an experiment (pure).

An experiment needs every run made the same way, so the flag sets, in one
place, what experiment runs used to set by hand:

- a clean scan (no finding carried over from an earlier run);
- require-complete (a run that leaves a file unread exits 5);
- exclusive use of the model server (no other quodeq run shares it);
- no default time limit (an explicit ``--time-limit`` is still honoured);
- no default cap on one dimension's seconds on the single-agent path (an
  explicit ``--max-duration`` is still honoured);
- no adaptive retries: a cut-off answer is a recorded failure for its files,
  never re-sent in smaller pieces or with thinking allowed, and the run never
  switches a model's thinking on part way;
- no stop after failures in a row once a file was analysed: the run goes
  through every file and counts the failures, and require-complete decides
  whether the run failed. A run in which nothing has succeeded still stops
  (a dead model server).

It leaves the files per call (``QUODEQ_FILES_PER_CALL``) and the JSON repair
re-asks as they are.

The analysis layer never sees "research" itself: it reads the two switches
``adaptive_retries`` and ``stop_after_failures``, which the profile turns off.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

# The time limit the profile sets when none was given: 0 means no limit.
NO_TIME_LIMIT = 0

RESEARCH_FLAG = "--research"
# The ``server`` of an Ollama identity record (``llm_bridge.model_identity``).
_OLLAMA = "ollama"
# Flags that ask for something the profile cannot give.
_CONFLICTS = (
    ("legacy_incremental", "--incremental", "a research run is always a clean scan"),
    ("diff_from", "--diff-from", "a research run reads every file, not the files changed since a ref"),
)


@dataclass(frozen=True, slots=True)
class ResearchProfile:
    """The settings a research run is made with."""

    clean_scan: bool = True
    require_complete: bool = True
    exclusive: bool = True
    time_limit_s: int = NO_TIME_LIMIT
    # The single-agent cap on one dimension's seconds: None means no cap.
    max_duration_s: int | None = None
    adaptive_retries: bool = False
    stop_after_failures: bool = False


def research_profile() -> ResearchProfile:
    """The research profile as data."""
    return ResearchProfile()


def research_conflict(chosen: Mapping[str, Any]) -> str | None:
    """Why the options in *chosen* cannot go with ``--research``, or None when they can.

    *chosen* maps option names (the parser's dests) to their values; a
    truthy value means the user asked for that option.
    """
    for dest, flag, reason in _CONFLICTS:
        if chosen.get(dest):
            return f"{RESEARCH_FLAG} cannot be combined with {flag}: {reason}."
    return None


def identity_problem(identity: Mapping[str, Any] | None) -> str | None:
    """Why *identity* (a ``model_identity`` record) does not say which model answered, or None.

    A research run refuses to start on a local model server that cannot
    say which weights it serves: an unreachable server, an unreadable
    answer, or a model the server does not list. Ollama sends a digest and
    a server version, so both are required there; a field a kind of server
    never sends (llama.cpp has no digest, oMLX no version) is not asked for.
    """
    if identity is None:
        return "the model server was not asked (no model or no server address)"
    if "unavailable" in identity:
        return f"the model server could not be asked: {identity['unavailable']}"
    errors = "; ".join(str(e) for e in identity.get("errors") or ())
    if not identity.get("reachable"):
        return f"the model server did not answer: {errors or 'no answer'}"
    model = identity.get("model")
    if not isinstance(model, Mapping) or not model:
        return f"the model server does not list the model: {errors or 'no entry'}"
    if identity.get("server") == _OLLAMA:
        missing = [name for name, value in (
            ("server version", identity.get("server_version")), ("model digest", model.get("digest")),
        ) if not value]
        if missing:
            return f"Ollama did not report the {' and the '.join(missing)}: {errors or 'not in its answer'}"
    return None
