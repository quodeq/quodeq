"""What a local model server says about the run's model, from fake HTTP answers."""
from __future__ import annotations

import http.client
import urllib.error

from quodeq.llm_bridge.model_identity import model_identity

_OLLAMA = "http://localhost:11434/v1"
_TAGS = {"models": [
    {"name": "other:7b", "model": "other:7b", "digest": "aaa"},
    {"name": "qwen3.8:27b-mlx", "model": "qwen3.8:27b-mlx", "digest": "5642e9", "size": 18174721847,
     "modified_at": "2026-12-01T06:09:40+01:00", "details": {"format": "safetensors", "runner": "mlx"}},
]}
_SHOW = {
    "details": {"format": "safetensors", "family": "", "families": None, "parameter_size": "",
                "quantization_level": "nvfp4", "parent_model": ""},
    "model_info": {"general.architecture": "qwen3", "qwen3.context_length": 262144,
                   "general.parameter_count": 27000000000},
    "capabilities": ["completion", "thinking"],
    "modified_at": "2026-12-01T06:09:40+01:00",
    "parameters": "temperature 0.6\ntop_k 20",
    "template": "{{ .Prompt }}", "license": "long text",
}


class FakeServer:
    """Answers by path; an exception value is raised instead of returned."""

    def __init__(self, answers):
        self.answers = answers
        self.asked = []

    def __call__(self, url, body, headers):
        path = url.split("://", 1)[1].split("/", 1)[1]
        self.asked.append(("/" + path, body, dict(headers)))
        answer = self.answers["/" + path]
        if isinstance(answer, Exception):
            raise answer
        return answer


def test_ollama_records_digest_quantisation_and_server_version():
    server = FakeServer({"/api/version": {"version": "0.40.18"}, "/api/tags": _TAGS, "/api/show": _SHOW})
    record = model_identity("ollama", "qwen3.8:27b-mlx", _OLLAMA, fetch=server)
    assert record["server"] == "ollama" and record["server_version"] == "0.40.18"
    assert record["reachable"] is True and "errors" not in record
    model = record["model"]
    assert (model["digest"], model["format"], model["quantization_level"], model["runner"]) == (
        "5642e9", "safetensors", "nvfp4", "mlx")
    assert (model["architecture"], model["context_length"], model["parameter_count"]) == ("qwen3", 262144, 27000000000)
    assert model["parameters"] == "temperature 0.6\ntop_k 20"
    # Empty fields are left out, never guessed; the template and licence are not kept.
    assert "family" not in model and "parameter_size" not in model and "template" not in model
    assert ("/api/show", {"model": "qwen3.8:27b-mlx"}, {}) in server.asked


def test_ollama_tagless_name_matches_latest():
    tags = {"models": [{"name": "inkling:latest", "digest": "d1"}]}
    server = FakeServer({"/api/version": {"version": "1"}, "/api/tags": tags, "/api/show": {}})
    assert model_identity("ollama", "inkling", _OLLAMA, fetch=server)["model"]["digest"] == "d1"


def test_unreachable_server_is_recorded_not_raised():
    down = urllib.error.URLError("Connection refused")
    server = FakeServer({"/api/version": down, "/api/tags": down, "/api/show": down})
    record = model_identity("ollama", "gemma4:26b", _OLLAMA, fetch=server)
    assert record["reachable"] is False and "model" not in record
    assert len(record["errors"]) == 1 and record["requested"] == "gemma4:26b"
    # A server that does not connect is asked once, so a hung one costs one timeout.
    assert [path for path, _, _ in server.asked] == ["/api/version"]


def test_a_server_that_hangs_up_mid_answer_is_recorded_not_raised():
    cut = http.client.IncompleteRead(b"{")
    server = FakeServer({"/api/version": http.client.BadStatusLine("x"), "/api/tags": cut, "/api/show": cut})
    record = model_identity("ollama", "gemma4:26b", _OLLAMA, fetch=server)
    assert record["reachable"] is False and len(record["errors"]) == 3


def test_an_http_error_status_does_not_stop_the_other_questions():
    refused = urllib.error.HTTPError("u", 404, "not found", None, None)
    server = FakeServer({"/api/version": refused, "/api/tags": _TAGS, "/api/show": _SHOW})
    record = model_identity("ollama", "qwen3.8:27b-mlx", _OLLAMA, fetch=server)
    assert record["reachable"] is True and record["model"]["digest"] == "5642e9"


def test_unknown_model_keeps_what_the_server_did_answer():
    server = FakeServer({"/api/version": {"version": "0.40.18"}, "/api/tags": _TAGS,
                         "/api/show": ValueError("bad json")})
    record = model_identity("ollama", "missing:1b", _OLLAMA, fetch=server)
    assert record["reachable"] is True and record["server_version"] == "0.40.18"
    assert any("no model named" in e for e in record["errors"])


def test_llamacpp_records_the_v1_models_entry_and_meta():
    models = {"data": [{"id": "model.gguf", "owned_by": "llamacpp", "created": 1,
                        "meta": {"n_params": 7, "size": 9, "n_ctx_train": 4096, "other": "x"}}]}
    props = {"build_info": "b6100-abc", "model_path": "/models/qwen-27b-Q4_K_M.gguf",
             "default_generation_settings": {"n_ctx": 32768}, "chat_template": "long"}
    server = FakeServer({"/v1/models": models, "/props": props})
    record = model_identity("llamacpp", "anything", "http://localhost:8080/v1", fetch=server)
    assert record["model"] == {"id": "model.gguf", "owned_by": "llamacpp", "created": 1,
                               "n_params": 7, "size": 9, "n_ctx_train": 4096,
                               "model_file": "qwen-27b-Q4_K_M.gguf", "n_ctx": 32768}
    assert record["server_version"] == "b6100-abc" and "errors" not in record


def test_omlx_sends_its_key_and_matches_by_id():
    server = FakeServer({"/v1/models": {"data": [{"id": "a"}, {"id": "b", "owned_by": "omlx"}]}})
    record = model_identity("omlx", "b", "http://localhost:8000/v1", api_key="k", fetch=server)
    assert record["model"] == {"id": "b", "owned_by": "omlx"}
    assert server.asked[0][2] == {"Authorization": "Bearer k"}


def test_other_providers_have_no_identity():
    assert model_identity("openrouter", "m", "https://openrouter.ai/api/v1", fetch=FakeServer({})) is None
    assert model_identity("claude", "m", None) is None
