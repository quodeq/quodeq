"""What a local model server says about the model a run uses, asked once at run start.

The tag a run names (``gemma4:26b``) does not say which weights answered:
the same tag can be re-pulled, or point at safetensors with an ``nvfp4``
quantisation instead of a GGUF. So the run record keeps what the server
itself reports:

- Ollama: ``/api/version`` (server version), ``/api/tags`` (digest, size,
  modified time) and ``/api/show`` (format, family, parameter size,
  quantisation, runner, context length, the Modelfile parameters).
- llama.cpp and oMLX: their OpenAI-compatible ``/v1/models`` entry (id,
  owner, created; llama.cpp adds a ``meta`` block with sizes). llama.cpp's
  ``/props`` adds its build (as ``server_version``), the model file name,
  which carries the quantisation, and the context size. oMLX has no such
  endpoint, so its record has no version and no quantisation.

A server that does not connect is asked nothing more after the first
failure, so a hung server costs one timeout (5 s), not one per endpoint.

Only what the server answered is recorded; a field it does not send stays
absent, never guessed. A server that cannot be asked yields a record that
says so (``reachable: false`` with the error), and never fails the run.
Metadata calls only: nothing here generates text.
"""
from __future__ import annotations

import http.client
import json
import ntpath
import logging
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from typing import Any

from quodeq.llm_bridge._local_server import normalize_base
from quodeq.shared.url_validation import validate_url_safe

_log = logging.getLogger(__name__)

# The metadata endpoints answer from disk; /api/show of a large model can
# take a second or two, so a little more room than the /health probe.
_IDENTITY_TIMEOUT_S = 5
_MAX_BODY_BYTES = 4 * 1024 * 1024  # an /api/show body with its template is ~100 KB
_MAX_PARAMETERS_CHARS = 2000  # the Modelfile PARAMETER block, kept as text

SERVER_OLLAMA = "ollama"
SERVER_LLAMACPP = "llamacpp"
SERVER_OMLX = "omlx"
_OPENAI_COMPATIBLE = frozenset({SERVER_LLAMACPP, SERVER_OMLX})

# /api/show ``details`` fields kept as they are.
_OLLAMA_DETAIL_KEYS = (
    "format", "family", "families", "parameter_size", "quantization_level", "runner", "parent_model",
)
# llama.cpp's /v1/models ``meta`` fields worth keeping (all numbers).
_LLAMACPP_META_KEYS = ("n_params", "size", "n_ctx_train", "n_vocab", "n_embd", "vocab_type")

FetchJson = Callable[[str, "Mapping[str, Any] | None", "Mapping[str, str]"], Any]

# HTTPException covers a server that hangs up mid-answer or does not speak HTTP.
_FETCH_ERRORS = (
    urllib.error.URLError, OSError, http.client.HTTPException, ValueError, TypeError, AttributeError, KeyError,
)


def _fetch_json(url: str, body: Mapping[str, Any] | None, headers: Mapping[str, str]) -> Any:
    """GET *url* (POST when *body* is given) and decode the JSON answer.

    The run already sends its model calls to this host, so private
    addresses are allowed as they are for those calls.
    """
    validate_url_safe(url, allow_private=True)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=dict(headers))
    if data is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=_IDENTITY_TIMEOUT_S) as resp:  # noqa: S310 (checked above)
        return json.loads(resp.read(_MAX_BODY_BYTES))


def _error_text(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {str(exc)[:200]}"


def _same_tag(a: str, b: str) -> bool:
    """Ollama names a tagless model ``name:latest``; both spellings are the same model."""
    def full(name: str) -> str:
        return name if ":" in name.rsplit("/", 1)[-1] else f"{name}:latest"
    return full(a) == full(b)


def _ollama_tag_entry(tags: Any, model: str) -> dict[str, Any] | None:
    models = tags.get("models") if isinstance(tags, Mapping) else None
    for entry in models or ():
        if not isinstance(entry, Mapping):
            continue
        name = entry.get("model") or entry.get("name")
        if isinstance(name, str) and _same_tag(name, model):
            return dict(entry)
    return None


def _ollama_show_fields(show: Any) -> dict[str, Any]:
    if not isinstance(show, Mapping):
        return {}
    out: dict[str, Any] = {}
    details = show.get("details")
    if isinstance(details, Mapping):
        out.update({k: details[k] for k in _OLLAMA_DETAIL_KEYS if details.get(k) not in (None, "")})
    info = show.get("model_info")
    if isinstance(info, Mapping):
        arch = info.get("general.architecture")
        if isinstance(arch, str) and arch:
            out["architecture"] = arch
            ctx = info.get(f"{arch}.context_length")
            if isinstance(ctx, int):
                out["context_length"] = ctx
        count = info.get("general.parameter_count")
        if isinstance(count, int):
            out["parameter_count"] = count
    for key in ("modified_at", "capabilities"):
        if show.get(key):
            out[key] = show[key]
    params = show.get("parameters")
    if isinstance(params, str) and params.strip():
        out["parameters"] = params.strip()[:_MAX_PARAMETERS_CHARS]
    return out


class _Asker:
    """Asks one server and keeps what failed, and how many requests it answered."""

    def __init__(self, root: str, fetch: FetchJson, headers: Mapping[str, str] | None = None) -> None:
        self._root, self._fetch, self._headers = root, fetch, dict(headers or {})
        self.errors: list[str] = []
        self.answered = 0
        self.down = False  # set when the server did not connect: nothing more is asked

    @staticmethod
    def _not_connected(exc: BaseException) -> bool:
        # HTTPError is an OSError too, but it means the server answered.
        return isinstance(exc, OSError) and not isinstance(exc, urllib.error.HTTPError)

    def ask(self, path: str, body: Mapping[str, Any] | None = None) -> Any:
        """The decoded answer of *path*, None (and an error kept) when it failed."""
        if self.down:
            return None
        try:
            data = self._fetch(f"{self._root}{path}", body, self._headers)
        except _FETCH_ERRORS as exc:
            self.errors.append(f"{path}: {_error_text(exc)}")
            self.down = self.answered == 0 and self._not_connected(exc)
            return None
        self.answered += 1
        return data

    def finish(self, record: dict[str, Any], found: dict[str, Any]) -> dict[str, Any]:
        record["reachable"] = self.answered > 0
        if found:
            record["model"] = found
        if self.errors:
            record["errors"] = self.errors
        return record


def _present(source: Mapping[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {k: source[k] for k in keys if source.get(k) not in (None, "")}


def _ollama_identity(root: str, model: str, fetch: FetchJson) -> dict[str, Any]:
    record: dict[str, Any] = {"server": SERVER_OLLAMA}
    asker = _Asker(root, fetch)
    version = asker.ask("/api/version")
    if isinstance(version, Mapping) and isinstance(version.get("version"), str):
        record["server_version"] = version["version"]
    found: dict[str, Any] = {}
    tags = asker.ask("/api/tags")
    entry = _ollama_tag_entry(tags, model) if tags is not None else None
    if tags is not None and entry is None:
        asker.errors.append(f"/api/tags: no model named {model!r}")
    if entry is not None:
        found.update(_present(entry, ("digest", "size", "modified_at")))
    found.update(_ollama_show_fields(asker.ask("/api/show", {"model": model})))
    details = entry.get("details") if entry is not None else None
    if isinstance(details, Mapping):
        # /api/show is the fuller answer; the list fills what it left out (the runner, on MLX models).
        found.update({k: v for k, v in _present(details, _OLLAMA_DETAIL_KEYS).items() if k not in found})
    return asker.finish(record, found)


def _openai_models_identity(server: str, root: str, model: str, api_key: str, fetch: FetchJson) -> dict[str, Any]:
    asker = _Asker(root, fetch, {"Authorization": f"Bearer {api_key}"} if api_key else None)
    found: dict[str, Any] = {}
    data = asker.ask("/v1/models")
    entries = data.get("data") if isinstance(data, Mapping) else None
    ids = [e for e in entries or () if isinstance(e, Mapping) and isinstance(e.get("id"), str)]
    entry = next((e for e in ids if e["id"] == model), None)
    if entry is None and len(ids) == 1 and server == SERVER_LLAMACPP:
        entry = ids[0]  # llama-server serves one model whatever name the request carries
    if entry is not None:
        found.update(_present(entry, ("id", "owned_by", "created")))
        meta = entry.get("meta")
        if isinstance(meta, Mapping):
            found.update(_present(meta, _LLAMACPP_META_KEYS))
    elif data is not None:
        asker.errors.append(f"/v1/models: no model named {model!r}")
    record: dict[str, Any] = {"server": server}
    if server == SERVER_LLAMACPP and data is not None:
        _llamacpp_props(asker.ask("/props"), record, found)
    return asker.finish(record, found)


def _llamacpp_props(props: Any, record: dict[str, Any], found: dict[str, Any]) -> None:
    """What llama-server's ``/props`` adds: build, model file, context size."""
    if not isinstance(props, Mapping):
        return
    if isinstance(props.get("build_info"), str) and props["build_info"]:
        record["server_version"] = props["build_info"]
    path = props.get("model_path")
    if isinstance(path, str) and path:
        found["model_file"] = ntpath.basename(path)  # the name only: it carries the quantisation
    settings = props.get("default_generation_settings")
    if isinstance(settings, Mapping) and isinstance(settings.get("n_ctx"), int):
        found["n_ctx"] = settings["n_ctx"]


def server_kind(provider: str | None) -> str | None:
    """The kind of local server *provider* is, None for any other provider."""
    if provider == SERVER_OLLAMA or provider in _OPENAI_COMPATIBLE:
        return provider
    return None


def model_identity(
    provider: str | None, model: str | None, api_base: str | None, *,
    api_key: str = "", fetch: FetchJson | None = None,
) -> dict[str, Any] | None:
    """What the local server behind *provider* says about *model*, None for other providers.

    An unreachable server or an unreadable answer is recorded as
    ``reachable: false`` with the errors; it does not raise.
    """
    kind = server_kind(provider)
    if kind is None or not model or not api_base:
        return None
    fetch = fetch or _fetch_json
    root = normalize_base(api_base)
    if kind == SERVER_OLLAMA:
        record = _ollama_identity(root, model, fetch)
    else:
        record = _openai_models_identity(kind, root, model, api_key, fetch)
    if not record["reachable"]:
        _log.warning("Could not ask %s about model %s: %s", provider, model, "; ".join(record.get("errors", ())))
    record["requested"] = model
    return record
