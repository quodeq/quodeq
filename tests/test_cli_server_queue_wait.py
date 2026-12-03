"""model_server_turn publishes a waiting run to its status and to the job's marker stream."""
from __future__ import annotations

import functools
import os

import pytest

from quodeq import cli_server_queue as q
from quodeq.analysis.runner import EvaluationError
from quodeq.core.run.server_queue import QueueRequest, enqueue, try_acquire
from quodeq.data.fs.server_queue_store import ServerQueueFile
from quodeq.shared.constants import CC_PHASE_QUEUE_WAIT
from tests.test_cli_server_queue import _Clock, _args, _providers  # noqa: F401 - autouse fixture


def test_a_wait_reaches_the_status_and_the_marker_stream_then_clears(tmp_path, monkeypatch):
    queue_dir = tmp_path / "q"
    store = ServerQueueFile(queue_dir, "http://localhost:11434")
    store.transact(lambda s: try_acquire(enqueue(s, QueueRequest("other", pid=os.getpid(), label="run r0"), "t"), "other", "t"))
    monkeypatch.setattr(q, "ServerLease", functools.partial(q.ServerLease, clock=_Clock()))
    markers: list = []
    monkeypatch.setattr(q, "emit_marker", lambda phase, **kw: markers.append((phase, kw)))
    shown: list = []
    with pytest.raises(EvaluationError):
        with q.model_server_turn(_args(queue_timeout=10), tmp_path, "ollama", queue_dir=queue_dir, on_wait=shown.append):
            pass
    assert shown[0].holder.label == "run r0" and shown[-1] is None
    assert [p for p, _ in markers] == [CC_PHASE_QUEUE_WAIT, CC_PHASE_QUEUE_WAIT]
    assert markers[0][1]["wait"]["holder"]["label"] == "run r0" and markers[-1][1] == {"wait": None}
