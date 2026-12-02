"""Ollama-specific integration: server status, model list, VRAM estimation."""
from __future__ import annotations

import json
import logging
import platform
import subprocess
import urllib.request
import urllib.error
from collections.abc import Callable
from typing import Any, TypeVar

from quodeq.config.llm_bridge_env import ollama_base_url
from quodeq.llm_bridge._constants import LOCAL_SERVER_PROBE_TIMEOUT_S
from quodeq.llm_bridge._local_server import concurrency_result, server_address
from quodeq.shared.constants import SYSTEM_DARWIN, SYSTEM_LINUX
from quodeq.shared.url_validation import validate_url_safe

_log = logging.getLogger(__name__)
_T = TypeVar("_T")

# The /health body's own status word (llama-server and omlx both send it);
# not a quodeq vocabulary.
HEALTH_OK = "ok"
_MAX_PARALLEL_AGENTS = 5
_SYSCTL_TIMEOUT_S = 3
_NVIDIA_SMI_TIMEOUT_S = 5
# KV-cache/context overhead beyond a model's raw weight size, applied when
# sizing how many concurrent agents fit in GPU memory.
_CONTEXT_OVERHEAD_FACTOR = 1.3
_MIB_TO_BYTES = 1024 * 1024
# Per-context host-memory budget when a backend reports no real VRAM/size
# data (llamacpp's /v1/models and omlx alike): assume the loaded model
# occupies this fraction of detected host memory. Shared so both bridges'
# fallback estimate agrees.
DEFAULT_MEMORY_FRACTION = 0.5


def _resolved_base(base_url: str | None) -> str:
    """Return *base_url*, or the ``OLLAMA_BASE_URL`` default when None."""
    return base_url if base_url is not None else ollama_base_url()


def _safe_request(url: str) -> urllib.request.Request:
    """Build a Request for *url* after an SSRF check.

    Ollama normally runs on localhost, so loopback is allowed. Private-range
    IPs (10.x, 192.168.x) and link-local/metadata addresses (169.254.x) are
    rejected. Raises ``ValueError`` for unsafe URLs.
    """
    validate_url_safe(url, allow_loopback=True)
    return urllib.request.Request(url)


_PROBE_ERRORS = (urllib.error.URLError, ConnectionRefusedError, OSError,
                 ValueError, KeyError, TypeError, AttributeError)


def _get_json(url: str, parse: Callable[[Any], _T], failure: str, fallback: _T) -> _T:
    """GET *url* and return ``parse(body)``.

    A refused connection, an unsafe URL, a body that is not JSON or a body
    *parse* cannot read is logged as the *failure* warning (a ``%s`` format
    taking the exception) and answers *fallback*.
    """
    try:
        req = _safe_request(url)
        with urllib.request.urlopen(req, timeout=LOCAL_SERVER_PROBE_TIMEOUT_S) as resp:
            return parse(json.loads(resp.read()))
    except _PROBE_ERRORS as exc:
        _log.warning(failure, exc)
        return fallback


def get_ollama_status(base_url: str | None = None) -> dict:
    """Check if the Ollama server is running.

    *base_url* defaults to ``OLLAMA_BASE_URL``, resolved per call (not at
    import) so a variable set after this module loads is still honoured.
    """
    base_url = _resolved_base(base_url)
    return _get_json(
        f"{base_url}/api/version",
        lambda data: {
            "running": True,
            "version": data.get("version", "unknown"),
            "address": server_address(base_url),
        },
        "Ollama status check failed: %s",
        {"running": False, "error": "Connection failed"},
    )


def _model_list(data: Any) -> list[dict]:
    return [
        {
            "name": m["name"],
            "size": m.get("size", 0),
            "quantization": m.get("details", {}).get("quantization_level", ""),
            "family": m.get("details", {}).get("family", ""),
        }
        for m in data.get("models", [])
    ]


def list_ollama_models(base_url: str | None = None) -> list[dict]:
    """List installed Ollama models."""
    base_url = _resolved_base(base_url)
    return _get_json(f"{base_url}/api/tags", _model_list, "Could not list Ollama models: %s", [])


def _thinking_values(data: Any) -> list | None:
    """The thinking values in an ``/api/show`` answer: ``[False]`` for a model
    that cannot think, None for one whose levels the server does not list."""
    if "thinking" not in data.get("capabilities", []):
        return [False]
    values = (data.get("thinking") or {}).get("values")
    return list(values) if isinstance(values, list) and values else None


def get_ollama_thinking_values(model: str, base_url: str | None = None) -> list | None:
    """The thinking values *model* defines (``/api/show`` ``thinking.values``,
    e.g. ``[False, True]`` or ``[False, "low", "medium"]``), or None when the
    server cannot be reached or does not say."""
    base_url = _resolved_base(base_url)
    url = f"{base_url}/api/show"
    try:
        validate_url_safe(url, allow_loopback=True)
        req = urllib.request.Request(
            url, data=json.dumps({"model": model}).encode(),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req, timeout=LOCAL_SERVER_PROBE_TIMEOUT_S) as resp:
            return _thinking_values(json.loads(resp.read()))
    except _PROBE_ERRORS as exc:
        _log.warning("Could not read the thinking levels of %s from Ollama: %s", model, exc)
        return None


def _first_running_model(data: Any) -> dict | None:
    models = data.get("models", [])
    if not models:
        return None
    m = models[0]
    return {"name": m["name"], "size": m.get("size", 0), "size_vram": m.get("size_vram", 0)}


def get_running_model_info(base_url: str | None = None) -> dict | None:
    """Get info about the currently loaded model (from /api/ps)."""
    base_url = _resolved_base(base_url)
    return _get_json(
        f"{base_url}/api/ps", _first_running_model,
        "Could not get running Ollama model info: %s", None,
    )


def estimate_max_agents(
    model_size: float,
    gpu_memory: float,
    overhead_factor: float = _CONTEXT_OVERHEAD_FACTOR,
) -> dict:
    """Estimate max parallel agents from model size and GPU memory."""
    if model_size <= 0 or gpu_memory <= 0:
        return {"estimate": 1, "model_size": model_size, "gpu_memory": gpu_memory}

    effective_size = model_size * overhead_factor
    max_contexts = int(gpu_memory / effective_size)
    estimate = max(1, min(max_contexts, _MAX_PARALLEL_AGENTS))

    return {
        "estimate": estimate,
        "model_size": model_size,
        "gpu_memory": gpu_memory,
    }


def detect_memory() -> float:
    """Detect total GPU/unified memory in bytes via platform dispatch.

    Currently supports:
    - **macOS (Darwin)**: reports unified memory via ``sysctl hw.memsize``.
    - **Linux**: queries NVIDIA discrete GPU memory via ``nvidia-smi``.

    Extension points: add branches for Windows (``wmic`` or WMI) and
    AMD ROCm (``rocm-smi``) as needed.

    Returns 0 if detection fails or the platform is unsupported.
    """
    system = platform.system()
    try:
        if system == SYSTEM_DARWIN:
            # macOS: unified memory — total system RAM is the GPU budget
            out = subprocess.check_output(["sysctl", "-n", "hw.memsize"], timeout=_SYSCTL_TIMEOUT_S)
            return float(out.strip())
        if system == SYSTEM_LINUX:
            # Try nvidia-smi for discrete GPU
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                timeout=_NVIDIA_SMI_TIMEOUT_S,
            )
            # First GPU, value in MiB
            mib = float(out.decode().strip().split("\n")[0])
            return mib * _MIB_TO_BYTES
    except (subprocess.SubprocessError, FileNotFoundError, ValueError, OSError) as exc:
        _log.debug("GPU memory detection failed, assuming 0: %s", exc)
    return 0


# Keep backward-compatible alias
_get_gpu_memory = detect_memory


def run_concurrency_test(
    model: str,
    base_url: str | None = None,
) -> dict:
    """Estimate max parallel agents based on VRAM usage.

    Queries the running model's VRAM footprint from Ollama /api/ps
    and compares against available GPU memory to estimate how many
    parallel contexts can fit.
    """
    base_url = _resolved_base(base_url)
    # Get VRAM used by the loaded model
    running = get_running_model_info(base_url)
    if not running or not running.get("size_vram"):
        # Model not loaded or no VRAM info — try model size from list
        models = list_ollama_models(base_url)
        match = next((m for m in models if m["name"] == model), None)
        model_size = match["size"] if match else 0
        vram_per_context = model_size
    else:
        vram_per_context = running["size_vram"]

    gpu_memory = _get_gpu_memory()

    if vram_per_context <= 0 or gpu_memory <= 0:
        return concurrency_result(
            1, vram_per_context, gpu_memory,
            "Could not detect VRAM" if gpu_memory <= 0 else "Could not determine model size",
        )

    result = estimate_max_agents(model_size=vram_per_context, gpu_memory=gpu_memory)
    return concurrency_result(result["estimate"], vram_per_context, gpu_memory)
