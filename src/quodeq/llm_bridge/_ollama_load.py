"""Load a model on an Ollama server before a run sends its first call.

A cold load of a large model can take longer than one call's read timeout,
so the first calls of a run would fail while the model loads. A generate
request with no prompt makes Ollama load the model and answer once it is in
memory. The caller decides when: ``quodeq evaluate`` does it only after the
run holds the model server, so a load never lands under another run.
"""
from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request

from quodeq.llm_bridge._local_server import normalize_base
from quodeq.shared.url_validation import validate_url_safe

_log = logging.getLogger(__name__)

DEFAULT_LOAD_TIMEOUT_S = 540.0
"""A cold 26B load has taken over 500 s on the CI Mac."""


def load_ollama_model(api_base: str, model: str, *, timeout_s: float = DEFAULT_LOAD_TIMEOUT_S) -> float | None:
    """Ask the Ollama server at *api_base* to load *model*; return the seconds it took, None on failure.

    Never raises: a failed load is logged and the run goes on, its first
    call then loads the model as it would have anyway.
    """
    url = f"{normalize_base(api_base)}/api/generate"
    body = json.dumps({"model": model}).encode("utf-8")
    start = time.monotonic()
    try:
        validate_url_safe(url, allow_loopback=True, allow_private=True)
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310 — URL checked above
            resp.read()
    except (urllib.error.URLError, OSError, ValueError) as exc:
        _log.warning("Could not load %s on %s before the run; its first call will: %s", model, api_base, exc)
        return None
    return time.monotonic() - start
