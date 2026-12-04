"""The research profile, its conflicts and the model identity it needs (pure)."""
from __future__ import annotations

import pytest

from quodeq.core.run.research import (
    NO_TIME_LIMIT, ResearchProfile, identity_problem, research_conflict, research_profile,
)


def test_the_profile_fixes_what_experiments_set_by_hand():
    assert research_profile() == ResearchProfile(
        clean_scan=True, require_complete=True, exclusive=True, time_limit_s=NO_TIME_LIMIT,
        adaptive_retries=False, stop_after_failures=False,
    )
    assert NO_TIME_LIMIT == 0


@pytest.mark.parametrize("chosen, flag", [
    ({"legacy_incremental": True}, "--incremental"),
    ({"diff_from": "origin/develop"}, "--diff-from"),
])
def test_contradictory_options_are_named(chosen, flag):
    assert research_conflict(chosen) == research_conflict({**chosen, "scope": "src"})
    assert f"--research cannot be combined with {flag}" in research_conflict(chosen)


def test_other_options_go_with_research():
    chosen = {"legacy_incremental": False, "diff_from": None, "scope": "src", "evidence_only": True,
              "clean_scan": True, "pool_budget": 600}
    assert research_conflict(chosen) is None


_OLLAMA_OK = {"server": "ollama", "reachable": True, "server_version": "0.12.0",
              "model": {"digest": "abc123", "size": 1}}


def test_a_full_ollama_identity_is_enough():
    assert identity_problem(_OLLAMA_OK) is None
    assert identity_problem({"server": "llamacpp", "reachable": True, "model": {"id": "m"}}) is None


@pytest.mark.parametrize("identity, says", [
    (None, "was not asked"),
    ({"unavailable": "OSError: boom"}, "could not be asked: OSError: boom"),
    ({"server": "ollama", "reachable": False, "errors": ["/api/version: refused"]}, "did not answer"),
    ({"server": "omlx", "reachable": True, "errors": ["/v1/models: no model named 'm'"]}, "does not list"),
    ({**_OLLAMA_OK, "server_version": None}, "server version"),
    ({**_OLLAMA_OK, "model": {"size": 1}}, "model digest"),
])
def test_an_unreadable_identity_is_a_problem(identity, says):
    assert says in identity_problem(identity)
