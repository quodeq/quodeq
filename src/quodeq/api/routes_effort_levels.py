"""The effort levels a provider and model offer, for the effort pickers.

A model server that lists its models' own thinking levels (Ollama) is asked
for the selected model; any other provider, or a server that cannot be
reached, answers with the provider's ``effort_levels``. ``source`` says which.
"""
from __future__ import annotations

from http import HTTPStatus

from flask import Flask, Response, jsonify, request

from quodeq.api._constants import CODE_INVALID_PARAM
from quodeq.api.helpers import json_error
from quodeq.core.run.effort import run_effort_levels
from quodeq.llm_bridge import get_provider_configs
from quodeq.llm_bridge.thinking_levels import model_thinking_values

# Longer than any model tag a server reports; a guard, not a format check.
_MAX_PARAM_CHARS = 256


def _param(name: str) -> str | None:
    value = request.args.get(name) or None
    return value[:_MAX_PARAM_CHARS] if value else None


def effort_levels() -> Response | tuple[Response, int]:
    """``GET /api/effort-levels?provider=&model=``: ``{"levels": [...], "source": "model"|"provider"}``."""
    provider, model = _param("provider"), _param("model")
    configs = get_provider_configs()
    if provider not in configs:
        return json_error("Unknown provider.", HTTPStatus.BAD_REQUEST, CODE_INVALID_PARAM)
    offered = run_effort_levels(provider, configs, model_thinking_values(provider, model))
    return jsonify({"levels": list(offered.levels), "source": offered.source})


def register_effort_level_routes(app: Flask) -> None:
    """Bind ``GET /api/effort-levels``."""
    app.get("/api/effort-levels")(effort_levels)
