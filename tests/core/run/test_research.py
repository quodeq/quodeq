"""The research profile and its conflicts (pure)."""
from __future__ import annotations

import pytest

from quodeq.core.run.research import (
    NO_TIME_LIMIT, ResearchProfile, research_conflict, research_profile,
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
