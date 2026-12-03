"""The run's temperature (AI_TEMPERATURE) reaches every model call it makes:
the answer, the repair re-ask and the retry of a cut answer."""
from __future__ import annotations

import pytest

from ._run_env_api_harness import _SNIPPETLESS, _run_api


class TestTemperatureReachesEveryCall:
    def test_temperature_defaults_to_today_s_value(self, tmp_path, monkeypatch):
        monkeypatch.delenv("AI_TEMPERATURE", raising=False)
        assert _run_api(tmp_path)[0].calls[0]["temperature"] == 0.1

    @pytest.mark.parametrize(("raw", "value"), [("0", 0.0), ("0.8", 0.8), ("2", 2.0)])
    def test_ai_temperature_reaches_the_call(self, tmp_path, monkeypatch, raw, value):
        monkeypatch.setenv("AI_TEMPERATURE", raw)
        assert _run_api(tmp_path)[0].calls[0]["temperature"] == value

    @pytest.mark.parametrize("raw", ["5", "warm", "-0.1", "0_1"])
    def test_a_temperature_that_is_not_one_fails_the_dimension(self, tmp_path, monkeypatch, raw):
        """Never sent as the default: the run start refuses it, and this is the backstop."""
        monkeypatch.setenv("AI_TEMPERATURE", raw)
        with pytest.raises(ValueError, match="is not a temperature"):
            _run_api(tmp_path)

    def test_the_repair_call_carries_the_temperature(self, tmp_path, monkeypatch):
        monkeypatch.setenv("AI_TEMPERATURE", "0.7")
        calls = _run_api(tmp_path, [_SNIPPETLESS])[0].calls
        assert [call["temperature"] for call in calls] == [0.7, 0.7]  # the answer, then the repair re-ask

    def test_the_cut_answer_retry_carries_the_temperature(self, tmp_path, monkeypatch):
        monkeypatch.setenv("AI_TEMPERATURE", "0.7")
        monkeypatch.delenv("AI_EFFORT", raising=False)
        cut = ('{"findings": [', "length")  # cut by the output budget both times
        calls = [call for client in _run_api(tmp_path, [cut]) for call in client.calls]
        assert [call["temperature"] for call in calls] == [0.7, 0.7]  # thinking off, then allowed
        assert calls[1]["extra_body"]["reasoning_effort"] != "none"
