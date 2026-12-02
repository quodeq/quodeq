"""Which servers are queued, the queue key, and the run's ``queue`` record."""
from __future__ import annotations

import pytest

from quodeq.core.run.server_queue import QueueClass
from quodeq.core.run.server_queue_policy import (
    QueueStats, is_queued_server, parse_queue_class, queue_settings, server_key,
)


@pytest.mark.parametrize(("ptype", "pid", "base", "queued"), [
    ("api", "ollama", "http://localhost:11434/v1", True),
    ("api", "ollama", "http://gpu-box:11434/v1", True),
    ("api", "custom", "http://127.0.0.1:9000/v1", True),
    ("api", "custom", "https://api.example.com/v1", False),
    ("api", "openrouter", "https://openrouter.ai/api/v1", False),
    ("cli", "claude", "", False),
    ("api", "ollama", "", False),
])
def test_only_local_model_servers_are_queued(ptype, pid, base, queued):
    assert is_queued_server(ptype, pid, base) is queued


def test_server_key_ignores_path_and_loopback_spelling():
    assert server_key("http://localhost:11434/v1") == "http://localhost:11434"
    assert server_key("http://127.0.0.1:11434") == server_key("http://[::1]:11434/v1/")
    assert server_key("https://Box.local/v1") == "https://box.local:443"


def test_queue_class_parsing():
    assert parse_queue_class(" Automated ") is QueueClass.AUTOMATED
    assert parse_queue_class("nightly") is None and parse_queue_class(None) is None


def test_queue_settings_record():
    stats = QueueStats(server="http://localhost:11434", queue_class=QueueClass.AUTOMATED, exclusive=False)
    stats.waited_s = 12.34567
    stats.add_yield("t1", "t2", 30.0)
    stats.add_yield("t3", "t4", 4.5)
    stats.waited_behind = 2
    block = queue_settings(stats)
    assert block == {
        "server": "http://localhost:11434", "class": "automated", "exclusive": False,
        "waited_s": 12.346, "outcome": "held", "yields": 2, "yielded_s": 34.5,
        "yield_intervals": [["t1", "t2"], ["t3", "t4"]], "waited_behind": 2, "model_load_s": None,
    }
