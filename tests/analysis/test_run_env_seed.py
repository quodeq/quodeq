"""The run's seed (AI_SEED) reaches every model call it makes: the answer, the
repair re-ask, the retry of a cut answer and the re-sent halves of a cut batch.
Unset, no call carries a seed, exactly as before seeds could be set."""
from __future__ import annotations

import pytest

from ._run_env_api_harness import _SNIPPETLESS, _run_api

_CUT = ('{"findings": [', "length")  # cut by the output budget every time


def _all_calls(clients):
    return [call for client in clients for call in client.calls]


class TestSeedReachesEveryCall:
    def test_no_seed_is_sent_when_unset(self, tmp_path, monkeypatch):
        monkeypatch.delenv("AI_SEED", raising=False)
        monkeypatch.delenv("AI_EFFORT", raising=False)
        calls = _all_calls(_run_api(tmp_path, [_SNIPPETLESS]))
        assert calls and all("seed" not in call for call in calls)

    @pytest.mark.parametrize(("raw", "value"), [("0", 0), ("42", 42), (" 7 ", 7), ("4294967294", 4294967294)])
    def test_ai_seed_reaches_the_call(self, tmp_path, monkeypatch, raw, value):
        monkeypatch.setenv("AI_SEED", raw)
        assert _run_api(tmp_path)[0].calls[0]["seed"] == value

    @pytest.mark.parametrize("raw", ["-1", "1.5", "lucky", "1_0", "+3", "4294967295"])
    def test_a_seed_that_is_not_one_fails_the_dimension(self, tmp_path, monkeypatch, raw):
        """Never sent without its seed: the run start refuses it, and this is the backstop."""
        monkeypatch.setenv("AI_SEED", raw)
        with pytest.raises(ValueError, match="is not a seed"):
            _run_api(tmp_path)

    def test_the_repair_call_carries_the_seed(self, tmp_path, monkeypatch):
        monkeypatch.setenv("AI_SEED", "42")
        calls = _run_api(tmp_path, [_SNIPPETLESS])[0].calls
        assert [call["seed"] for call in calls] == [42, 42]  # the answer, then the repair re-ask

    def test_the_cut_answer_retry_carries_the_seed(self, tmp_path, monkeypatch):
        monkeypatch.setenv("AI_SEED", "42")
        monkeypatch.delenv("AI_EFFORT", raising=False)
        calls = _all_calls(_run_api(tmp_path, [_CUT]))
        assert [call["seed"] for call in calls] == [42, 42]  # thinking off, then allowed
        assert calls[1]["extra_body"]["reasoning_effort"] != "none"

    def test_the_halves_of_a_cut_batch_carry_the_seed(self, tmp_path, monkeypatch):
        monkeypatch.setenv("AI_SEED", "42")
        monkeypatch.delenv("AI_EFFORT", raising=False)
        (tmp_path / "other.py").write_text("y = 2\n")
        calls = _all_calls(_run_api(tmp_path, [_CUT]))
        assert len(calls) > 2  # the two files, then each half on its own
        assert {call["seed"] for call in calls} == {42}
