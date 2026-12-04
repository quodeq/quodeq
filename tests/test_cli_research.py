"""``quodeq evaluate --research``: the flag, its conflicts, its settings and its record."""
from __future__ import annotations

import argparse
import json
import urllib.error
from pathlib import Path

import pytest

from quodeq import cli_evaluation
from quodeq.analysis.runner import AnalysisOptions, EvaluationError
from quodeq.analysis.run_types import RunConfig
from quodeq.cli_dry_run import dry_runs_root
from quodeq.cli_parser import build_parser
from quodeq.cli_research import apply_research_profile
from quodeq.cli_run_identity import record_run_start
from quodeq.cli_run_settings import run_settings
from quodeq.core.run.research import identity_problem
from quodeq.llm_bridge.model_identity import model_identity


def _parse(*argv: str) -> argparse.Namespace:
    return build_parser().parse_args(["evaluate", "repo", *argv])


def _research(*argv: str, env: dict[str, str] | None = None) -> argparse.Namespace:
    args = _parse("--research", *argv)
    assert apply_research_profile(args, env=env or {}) is None
    return args


def test_the_flag_is_off_by_default_and_leaves_a_normal_run_alone():
    args = _parse()
    before = dict(vars(args))
    assert args.research is False and apply_research_profile(args, env={}) is None
    assert vars(args) == before


def test_research_resolves_onto_the_existing_settings():
    args = _research()
    assert (args.clean_scan, args.require_complete, args.exclusive, args.pool_budget) == (True, True, True, 0)
    limits = cli_evaluation.resolve_limits(args, env={})
    assert (limits.incremental, limits.time_limit) == (False, 0)
    assert (limits.adaptive_retries, limits.stop_after_failures) == (False, False)


def test_a_normal_run_keeps_both_switches_on():
    limits = cli_evaluation.resolve_limits(_parse(), env={})
    assert (limits.adaptive_retries, limits.stop_after_failures) == (True, True)


def test_an_explicit_time_limit_is_honoured():
    args = _research("--time-limit", "900")
    assert args.pool_budget == 900 and "time_limit_s" not in args.research_filled


def test_a_time_limit_from_the_environment_is_ignored_with_a_warning(caplog):
    args = _research(env={"QUODEQ_TIME_LIMIT": "300"})
    assert args.pool_budget == 0 and "QUODEQ_TIME_LIMIT is ignored by --research" in caplog.text


@pytest.mark.parametrize("argv, flag", [
    (["--incremental"], "--incremental"),
    (["--diff-from", "origin/develop"], "--diff-from"),
])
def test_contradictory_flags_stop_the_run_before_it_starts(argv, flag, caplog, monkeypatch):
    monkeypatch.setattr(cli_evaluation, "resolve_evaluation_inputs", pytest.fail)
    assert cli_evaluation.run_evaluate(_parse("--research", *argv)) == 2
    assert f"--research cannot be combined with {flag}" in caplog.text


def _config(args: argparse.Namespace) -> RunConfig:
    limits = cli_evaluation.resolve_limits(args, env={})
    options = AnalysisOptions(time_limit=limits.time_limit, incremental=limits.incremental,
                              adaptive_retries=limits.adaptive_retries,
                              stop_after_failures=limits.stop_after_failures)
    return RunConfig(src=".", language="python", options=options)


def test_the_settings_record_says_research_and_what_it_set():
    args = _research("--require-complete")
    run, sources = run_settings(args, _config(args), provider="ollama", model="m", env={}, argv=[])
    assert (run["research"], run["exclusive"], run["adaptive_retries"], run["stop_after_failures"]) == (
        True, True, False, False)
    assert (run["clean_scan"], run["require_complete"], run["time_limit_s"], run["time_limit_auto"]) == (
        True, True, 0, False)
    assert (sources["time_limit_s"], sources["clean_scan"], sources["adaptive_retries"]) == ("research",) * 3
    assert sources["require_complete"] == "flag"


@pytest.mark.parametrize("provider, exclusive", [("ollama", True), ("openrouter", False), ("claude", False)])
def test_exclusive_is_recorded_only_where_the_run_gets_a_server_to_itself(provider, exclusive):
    """A local model server is queued; a cloud API or a CLI agent never is, so nothing is exclusive."""
    args = _research()
    run, sources = run_settings(args, _config(args), provider=provider, model="m", env={}, argv=[])
    assert (run["exclusive"], sources["exclusive"]) == (exclusive, "research")


def test_a_flag_given_with_research_keeps_the_source_of_a_flag():
    args = _research("--exclusive", "--clean-scan")
    _run, sources = run_settings(args, _config(args), provider="ollama", model="m", env={}, argv=[])
    assert (sources["exclusive"], sources["clean_scan"], sources["require_complete"]) == ("flag", "flag", "research")


def test_research_has_no_dimension_cap_unless_max_duration_is_given(caplog):
    env = {"QUODEQ_DEFAULT_MAX_DURATION": "60", "QUODEQ_MAX_DURATION": "60"}
    limits = cli_evaluation.resolve_limits(_research(env=env), env=env)
    assert (limits.max_duration, limits.default_max_duration) == (None, None)
    assert "QUODEQ_MAX_DURATION, QUODEQ_DEFAULT_MAX_DURATION is ignored by --research" in caplog.text
    assert cli_evaluation.resolve_limits(_research("--max-duration", "900"), env=env).max_duration == 900


def test_a_normal_run_keeps_its_dimension_cap():
    env = {"QUODEQ_DEFAULT_MAX_DURATION": "60", "QUODEQ_MAX_DURATION": "90"}
    limits = cli_evaluation.resolve_limits(_parse(), env=env)
    assert (limits.max_duration, limits.default_max_duration) == (90, 60)


@pytest.mark.parametrize("argv, value, source", [([], None, "research"), (["--max-duration", "900"], 900, "flag")])
def test_the_record_holds_the_dimension_cap_and_its_source(argv, value, source):
    args = _research(*argv)
    run, sources = run_settings(args, _config(args), provider="ollama", model="m", env={}, argv=[])
    assert (run["max_duration_s"], sources["max_duration_s"]) == (value, source)


def test_a_normal_record_has_no_research_keys():
    args = _parse()
    run, sources = run_settings(args, _config(args), provider="ollama", model="m", env={}, argv=[])
    keys = {"research", "exclusive", "adaptive_retries", "stop_after_failures", "max_duration_s"}
    assert not keys & set(run) and not keys & set(sources)


def _dry_run_record(tmp_path, monkeypatch, capsys, *flags: str) -> dict:
    """Dry-run a one-file repo with *flags*; the settings record from stdout's last JSON line."""
    monkeypatch.setenv("AI_PROVIDER", "claude")
    monkeypatch.delenv("AI_CMD", raising=False)
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.py").write_text("x = 1\n", encoding="utf-8")
    args = build_parser().parse_args(["evaluate", str(src), "--dry-run", "-d", "security", *flags])
    assert cli_evaluation.run_evaluate(args) == 0
    last = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert last["settings"] == json.loads(Path(last["settings_path"]).read_text(encoding="utf-8"))
    return last["settings"]


def test_a_research_dry_run_prints_the_profile(tmp_path, capsys, monkeypatch):
    run = _dry_run_record(tmp_path, monkeypatch, capsys, "--research")["run"]
    assert (run["research"], run["adaptive_retries"], run["stop_after_failures"]) == (True, False, False)
    assert (run["clean_scan"], run["require_complete"], run["time_limit_s"], run["time_limit_auto"]) == (
        True, True, 0, False)
    assert [p.name for p in dry_runs_root().iterdir()]


def test_a_normal_dry_run_writes_no_new_key(tmp_path, capsys, monkeypatch):
    record = _dry_run_record(tmp_path, monkeypatch, capsys)
    keys = {"research", "exclusive", "adaptive_retries", "stop_after_failures", "max_duration_s"}
    assert not keys & set(record["run"]) and not keys & set(record["sources"])


def test_no_time_limit_reaches_the_analysis_options():
    """0 is "no limit" all the way down: the options carry 0, never None (the automatic limit)."""
    args = _research()
    locals_ = cli_evaluation.RunConfigLocals(None, None, None, None, False)
    options = cli_evaluation.build_analysis_options(None, locals_, cli_evaluation.resolve_limits(args, env={}))
    assert (options.time_limit, options.incremental) == (0, False)
    assert (options.adaptive_retries, options.stop_after_failures) == (False, False)


_PULLED = {"server": "ollama", "reachable": True, "server_version": "0.12.0", "model": {"digest": "abc123"}}
_NOT_PULLED = {"server": "ollama", "reachable": True, "server_version": "0.12.0",
               "errors": ["/api/tags: no model named 'pool:7b'"]}
_UNREACHABLE = {"server": "ollama", "reachable": False, "errors": ["/api/version: refused"]}


@pytest.fixture
def server(monkeypatch):
    """A local Ollama that answers per model from *answers* (main ``m`` by default)."""
    for name in ("SUBAGENT_MODEL", "QUODEQ_SUBAGENT_MODEL"):
        monkeypatch.delenv(name, raising=False)
    answers = {"m": _PULLED}
    monkeypatch.setattr("quodeq.cli_run_identity.record_run_settings", lambda *a, **k: None)
    monkeypatch.setattr("quodeq.cli_run_identity.get_provider_configs",
                        lambda: {"ollama": {"api_base": "http://localhost:11434/v1"}})
    monkeypatch.setattr("quodeq.cli_run_identity.model_identity",
                        lambda provider, name, api_base, **_: dict(answers[name]))
    return answers


def _start(args, tmp_path, *, pool: str | None = None) -> None:
    config = _config(args)
    config.options.ai_model, config.options.subagent_model = "m", pool
    record_run_start(args, config, tmp_path, provider="ollama", model="m")


def test_research_refuses_a_model_server_that_cannot_say_which_model_it_serves(tmp_path, server):
    server["m"] = _UNREACHABLE
    with pytest.raises(EvaluationError, match="--research needs the identity of model 'm'"):
        _start(_research(), tmp_path)


def test_research_refuses_a_pool_model_that_was_never_pulled(tmp_path, server):
    """The run's own model is readable; the file pool's is not on the server."""
    server["pool:7b"] = _NOT_PULLED
    with pytest.raises(EvaluationError, match="model 'pool:7b' from its server, and the model server does not list"):
        _start(_research(), tmp_path, pool="pool:7b")


def test_research_starts_when_every_model_is_readable(tmp_path, server):
    server["pool:7b"] = _PULLED
    _start(_research(), tmp_path, pool="pool:7b")


def test_a_research_dry_run_only_warns_and_a_normal_run_never_checks(tmp_path, server, caplog):
    server["pool:7b"] = _NOT_PULLED
    _start(_research("--dry-run"), tmp_path, pool="pool:7b")
    assert "model 'pool:7b'" in caplog.text and "A real run would not start" in caplog.text
    server["m"] = _UNREACHABLE
    _start(_parse(), tmp_path, pool="pool:7b")


def test_what_ollama_reports_for_a_model_never_pulled_is_a_problem():
    """The real identity reader on a missing model: listed nowhere, /api/show answers 404."""
    def fetch(url, body, headers):
        if url.endswith("/api/version"):
            return {"version": "0.12.0"}
        if url.endswith("/api/tags"):
            return {"models": [{"model": "other:1b", "digest": "d"}]}
        raise urllib.error.HTTPError(url, 404, "model not found", {}, None)

    identity = model_identity("ollama", "pool:7b", "http://localhost:11434/v1", fetch=fetch)
    assert identity["reachable"] is True and "model" not in identity
    assert identity_problem(identity).startswith("the model server does not list the model")
