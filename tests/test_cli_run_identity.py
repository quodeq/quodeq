"""The ``standards`` and ``model_identity`` sections of a run's settings.json."""
from __future__ import annotations

import hashlib
import http.client
import json

import pytest

from quodeq.analysis.run_standards_record import standards_record
from quodeq.analysis.runner import AnalysisOptions
from quodeq.analysis.run_types import RunConfig
from quodeq.cli_run_identity import record_run_identity
from quodeq.data.fs.run_settings_store import read_run_settings, record_run_section, write_run_settings


def _standards(tmp_path):
    compiled = tmp_path / "standards" / "compiled"
    compiled.mkdir(parents=True)
    (compiled / "security.json").write_text(json.dumps({"id": "security", "version": "2023.11"}))
    evaluators = tmp_path / "evaluators"
    evaluators.mkdir()
    (evaluators / "house.json").write_text('{"id": "house"}')
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    (prompts / "evaluation_rules.md").write_text("rules")
    return compiled.parent, evaluators, prompts


def _config(tmp_path, dimensions, **options):
    standards, evaluators, prompts = _standards(tmp_path)
    return RunConfig(src=".", language="python", standards_dir=standards, evaluators_dir=evaluators,
                     prompts_dir=prompts, options=AnalysisOptions(dimensions=dimensions, **options))


@pytest.fixture(autouse=True)
def _no_pool_model_from_the_shell(monkeypatch):
    for name in ("SUBAGENT_MODEL", "QUODEQ_SUBAGENT_MODEL"):
        monkeypatch.delenv(name, raising=False)


def _run_dir(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    return run_dir


def test_standards_are_hashed_per_dimension(tmp_path):
    record = standards_record(_config(tmp_path, ["security", "house", "gone"]))
    dims = record["dimensions"]
    compiled = (tmp_path / "standards" / "compiled" / "security.json").read_bytes()
    assert dims["security"] == {"source": "compiled", "sha256": hashlib.sha256(compiled).hexdigest(),
                                "version": "2023.11", "overrides": False}
    assert dims["house"]["source"] == "evaluators" and dims["house"]["version"] is None
    assert dims["gone"] == {"source": None, "sha256": None}
    assert record["prompts_sha256"]


def test_no_dimension_list_records_every_installed_standard(tmp_path):
    assert set(standards_record(_config(tmp_path, None))["dimensions"]) == {"security", "house"}


def test_sections_round_trip_next_to_the_settings(tmp_path):
    write_run_settings(tmp_path, {"provider": "ollama"}, {})
    record_run_section(tmp_path, "model_identity", {"server": "ollama", "reachable": False})
    record = read_run_settings(tmp_path)
    assert record["run"] == {"provider": "ollama"} and record["schema_version"] == 1
    assert record["model_identity"] == {"server": "ollama", "reachable": False}


def test_record_run_identity_asks_the_local_server(tmp_path, monkeypatch):
    seen = {}

    def fake_identity(provider, model, api_base, *, api_key=""):
        seen.update(provider=provider, model=model, api_base=api_base)
        return {"server": provider, "reachable": True, "requested": model}

    monkeypatch.setattr("quodeq.cli_run_identity.model_identity", fake_identity)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    record_run_identity(_config(tmp_path, ["security"]), run_dir, provider="ollama", model="gemma4:26b")
    record = read_run_settings(run_dir)
    assert record["model_identity"]["requested"] == "gemma4:26b"
    assert seen["api_base"].endswith("/v1")
    assert record["standards"]["dimensions"]["security"]["version"] == "2023.11"


def test_cloud_and_cli_providers_get_no_model_identity(tmp_path, monkeypatch):
    monkeypatch.setattr("quodeq.cli_run_identity.model_identity", lambda *a, **k: 1 / 0)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    record_run_identity(_config(tmp_path, ["security"]), run_dir, provider="claude", model="opus")
    assert "model_identity" not in read_run_settings(run_dir)


def test_a_server_that_breaks_mid_answer_never_stops_the_run(tmp_path, monkeypatch):
    def broken(*_a, **_k):
        raise http.client.IncompleteRead(b"{")

    monkeypatch.setattr("quodeq.cli_run_identity.model_identity", broken)
    monkeypatch.setattr("quodeq.cli_run_identity.standards_record", lambda _c: 1 / 0)
    run_dir = _run_dir(tmp_path)
    record_run_identity(_config(tmp_path, ["security"]), run_dir, provider="ollama", model="gemma4:26b")
    record = read_run_settings(run_dir)
    assert record["model_identity"]["unavailable"].startswith("IncompleteRead")
    assert record["standards"]["unavailable"].startswith("ZeroDivisionError")


def test_a_different_pool_model_gets_its_own_identity(tmp_path, monkeypatch):
    asked = []

    def fake_identity(provider, model, api_base, *, api_key=""):
        asked.append(model)
        return {"server": provider, "reachable": True, "requested": model}

    monkeypatch.setattr("quodeq.cli_run_identity.model_identity", fake_identity)
    monkeypatch.setenv("QUODEQ_SUBAGENT_MODEL", "small:4b")
    run_dir = _run_dir(tmp_path)
    record_run_identity(_config(tmp_path, ["security"], ai_model="big:27b"), run_dir,
                        provider="ollama", model="big:27b")
    record = read_run_settings(run_dir)
    assert asked == ["big:27b", "small:4b"]
    assert record["subagent_model_identity"]["requested"] == "small:4b"


def test_the_pool_model_is_not_asked_when_the_server_did_not_answer(tmp_path, monkeypatch):
    asked = []

    def fake_identity(provider, model, api_base, *, api_key=""):
        asked.append(model)
        return {"server": provider, "reachable": False, "requested": model}

    monkeypatch.setattr("quodeq.cli_run_identity.model_identity", fake_identity)
    run_dir = _run_dir(tmp_path)
    config = _config(tmp_path, ["security"], ai_model="big:27b", subagent_model="small:4b")
    record_run_identity(config, run_dir, provider="ollama", model="big:27b")
    assert asked == ["big:27b"] and "subagent_model_identity" not in read_run_settings(run_dir)
