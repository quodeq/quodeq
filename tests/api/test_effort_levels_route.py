"""GET /api/effort-levels: the selected model's own levels when its server lists them."""
from __future__ import annotations

from http import HTTPStatus
from unittest.mock import patch

import pytest

from quodeq.api.app import create_app

_ASK = "quodeq.api.routes_effort_levels.model_thinking_values"


@pytest.fixture()
def client():
    with create_app(test_config={"TESTING": True}).test_client() as c:
        yield c


def test_a_model_with_a_thinking_switch_offers_off_and_on(client):
    with patch(_ASK, return_value=[False, True]) as ask:
        resp = client.get("/api/effort-levels?provider=ollama&model=gemma4:26b-mlx")
    assert resp.get_json() == {"levels": ["none", "on"], "source": "model"}
    ask.assert_called_once_with("ollama", "gemma4:26b-mlx")


def test_a_model_with_named_levels_offers_exactly_those(client):
    with patch(_ASK, return_value=[False, "low", "medium", "xhigh"]):
        resp = client.get("/api/effort-levels?provider=ollama&model=qwen")
    assert resp.get_json()["levels"] == ["none", "low", "medium", "xhigh"]


def test_a_server_that_cannot_tell_falls_back_to_the_provider_list(client):
    with patch(_ASK, return_value=None):
        resp = client.get("/api/effort-levels?provider=omlx&model=m")
    assert resp.get_json() == {"levels": ["none", "minimal", "low", "medium", "high"], "source": "provider"}


def test_an_unknown_provider_is_refused(client):
    resp = client.get("/api/effort-levels?provider=nope")
    assert resp.status_code == HTTPStatus.BAD_REQUEST
