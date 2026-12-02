"""quodeq evaluate and the model-server queue: options, which runs queue, the record, the timeout."""
from __future__ import annotations

import argparse
import functools
import json
import os

import pytest

from quodeq import cli_server_queue as q
from quodeq.analysis import server_turn
from quodeq.analysis.runner import EvaluationError
from quodeq.core.run.server_queue import QueueClass, QueueRequest, enqueue, try_acquire
from quodeq.data.fs.run_settings_store import write_run_settings
from quodeq.data.fs.server_queue_store import ServerQueueFile

_PROVIDERS = {
    "ollama": {"type": "api", "api_base": "http://localhost:11434/v1"},
    "openrouter": {"type": "api", "api_base": "https://openrouter.ai/api/v1"},
    "claude": {"type": "cli"},
}


def _args(**kw) -> argparse.Namespace:
    base = {"queue_class": None, "exclusive": False, "queue_timeout": None, "dry_run": False}
    return argparse.Namespace(**{**base, **kw})


@pytest.fixture(autouse=True)
def _providers(monkeypatch):
    monkeypatch.setattr(q, "get_provider_configs", lambda: _PROVIDERS)
    yield
    server_turn.install_server_gate(None)


def test_defaults_are_manual_not_exclusive_six_hours():
    opts = q.resolve_queue_options(_args(), env={})
    assert opts == q.QueueOptions(QueueClass.MANUAL, False, 21600.0)


def test_flags_win_over_env():
    env = {"QUODEQ_QUEUE_CLASS": "manual", "QUODEQ_QUEUE_TIMEOUT": "5"}
    opts = q.resolve_queue_options(_args(queue_class="automated", queue_timeout=0), env=env)
    assert opts.queue_class is QueueClass.AUTOMATED and opts.timeout_s is None


def test_env_sets_class_exclusive_and_timeout():
    env = {"QUODEQ_QUEUE_CLASS": "AUTOMATED", "QUODEQ_EXCLUSIVE": "1", "QUODEQ_QUEUE_TIMEOUT": "90"}
    assert q.resolve_queue_options(_args(), env=env) == q.QueueOptions(QueueClass.AUTOMATED, True, 90.0)


@pytest.mark.parametrize("env", [
    {"QUODEQ_QUEUE_CLASS": "nightly"}, {"QUODEQ_QUEUE_TIMEOUT": "soon"}, {"QUODEQ_QUEUE_TIMEOUT": "-1"},
    {"QUODEQ_QUEUE_TIMEOUT": "nan"}, {"QUODEQ_QUEUE_TIMEOUT": "inf"}, {"QUODEQ_EXCLUSIVE": "maybe"},
])
def test_bad_env_values_are_refused(env):
    with pytest.raises(ValueError):
        q.resolve_queue_options(_args(), env=env)


@pytest.mark.parametrize(("raw", "on"), [("1", True), ("true", True), (" YES ", True), ("on", True),
                                         ("0", False), ("off", False), ("False", False)])
def test_exclusive_takes_the_usual_on_off_spellings(raw, on):
    assert q.resolve_queue_options(_args(), env={"QUODEQ_EXCLUSIVE": raw}).exclusive is on


def test_bad_env_is_an_argument_error_before_the_run(monkeypatch):
    monkeypatch.setenv("QUODEQ_EXCLUSIVE", "maybe")
    assert "QUODEQ_EXCLUSIVE='maybe'" in q.queue_args_error(_args())


def test_only_local_api_providers_have_a_queue_key():
    assert q.queued_server_key("ollama") == "http://localhost:11434"
    assert q.queued_server_key("openrouter") is None
    assert q.queued_server_key("claude") is None and q.queued_server_key(None) is None


def test_unqueued_run_and_dry_run_pass_straight_through(tmp_path):
    with q.model_server_turn(_args(), tmp_path, "claude", queue_dir=tmp_path) as stats:
        assert stats is None
    with q.model_server_turn(_args(dry_run=True), tmp_path, "ollama", queue_dir=tmp_path) as stats:
        assert stats is None
    assert not list(tmp_path.glob("*.json"))


def test_automated_run_holds_the_server_installs_the_gate_and_records_it(tmp_path, monkeypatch):
    monkeypatch.delenv("QUODEQ_QUEUE_CLASS", raising=False)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    queue_dir = tmp_path / "queue"
    with q.model_server_turn(_args(queue_class="automated"), run_dir, "ollama", queue_dir=queue_dir):
        write_run_settings(run_dir, {"model": "m"}, {})  # the run's own record, written inside the turn
        held = ServerQueueFile(queue_dir, "http://localhost:11434").read().holder
        assert held is not None and held.entry.pid == os.getpid()
        assert server_turn._gate is not None
    assert server_turn._gate is None
    assert ServerQueueFile(queue_dir, "http://localhost:11434").read().holder is None
    record = json.loads((run_dir / "settings.json").read_text(encoding="utf-8"))
    assert record["run"] == {"model": "m"}
    assert record["queue"]["class"] == "automated" and record["queue"]["yields"] == 0


def test_manual_run_gets_no_gate(tmp_path):
    with q.model_server_turn(_args(queue_class="manual"), tmp_path, "ollama", queue_dir=tmp_path / "q"):
        assert server_turn._gate is None


class _Clock:
    t = 0.0

    def monotonic(self):
        return self.t

    def now_iso(self):
        return "t"

    def sleep(self, seconds):
        self.t += seconds


def test_wait_timeout_is_an_evaluation_error(tmp_path, monkeypatch):
    queue_dir = tmp_path / "q"
    store = ServerQueueFile(queue_dir, "http://localhost:11434")
    store.transact(lambda s: try_acquire(enqueue(s, QueueRequest("other", pid=os.getpid()), "t"), "other", "t"))
    monkeypatch.setattr(q, "ServerLease", functools.partial(q.ServerLease, clock=_Clock()))
    with pytest.raises(EvaluationError, match="Gave up after waiting"):
        with q.model_server_turn(_args(queue_timeout=10), tmp_path, "ollama", queue_dir=queue_dir):
            pass
    assert [e.token for e in store.read().waiting] == []
    queue = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))["queue"]
    assert queue["waited_s"] == 10.0 and queue["outcome"] == "timed_out"


def test_an_unusable_queue_is_an_evaluation_error(tmp_path, monkeypatch):
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("", encoding="utf-8")
    monkeypatch.setattr(q, "ServerLease", functools.partial(q.ServerLease, clock=_Clock()))
    with pytest.raises(EvaluationError, match="Could not start"):
        with q.model_server_turn(_args(), tmp_path, "ollama", queue_dir=blocker / "q"):
            pass
    queue = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))["queue"]
    assert queue["outcome"] == "unavailable"


def test_bad_options_past_the_argument_check_are_an_evaluation_error(tmp_path, monkeypatch):
    monkeypatch.setenv("QUODEQ_QUEUE_CLASS", "nightly")
    with pytest.raises(q.QueueOptionsError, match="not a queue class"):
        with q.model_server_turn(_args(), tmp_path, "ollama", queue_dir=tmp_path / "q"):
            pass


def test_a_stepped_aside_run_stops_waiting_on_cancel_or_deadline(monkeypatch):
    class _Options:
        deadline_at = None

    class _Config:
        options = _Options()

    stop = q._stop_waiting(_Config())
    monkeypatch.setattr(q.cancellation, "is_cancelled", lambda: False)
    assert not stop()
    _Options.deadline_at = 0.0  # long gone on the monotonic clock
    assert stop()
    _Options.deadline_at = None
    monkeypatch.setattr(q.cancellation, "is_cancelled", lambda: True)
    assert stop()
    assert q._stop_waiting(None)()  # no config: only the cancel counts


def test_warm_model_runs_only_for_ollama_with_the_env_flag(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(q, "load_ollama_model", lambda base, model: calls.append((base, model)) or 2.5)
    monkeypatch.setenv("AI_MODEL", "gemma4:26b-mlx")
    monkeypatch.delenv("QUODEQ_WARM_MODEL", raising=False)
    with q.model_server_turn(_args(), tmp_path, "ollama", queue_dir=tmp_path / "q") as stats:
        assert stats.model_load_s is None
    monkeypatch.setenv("QUODEQ_WARM_MODEL", "1")
    with q.model_server_turn(_args(), tmp_path, "ollama", queue_dir=tmp_path / "q") as stats:
        assert stats.model_load_s == 2.5
    assert calls == [("http://localhost:11434/v1", "gemma4:26b-mlx")]
    record = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert record["queue"]["model_load_s"] == 2.5
