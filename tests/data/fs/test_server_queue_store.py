"""The model-server line on disk: atomic changes, stale entries dropped, damage tolerated."""
from __future__ import annotations

import json

from quodeq.core.run.server_queue import QueueClass, QueueRequest, enqueue, try_acquire
from quodeq.data.fs.server_queue_store import ServerQueueFile, default_queue_dir

_T = "2026-12-02T10:00:00+00:00"


def test_changes_persist_across_handles(tmp_path):
    first = ServerQueueFile(tmp_path, "http://localhost:11434", alive=lambda pid: True)
    first.transact(lambda s: try_acquire(enqueue(s, QueueRequest("a", pid=1), _T), "a", _T))
    second = ServerQueueFile(tmp_path, "http://localhost:11434", alive=lambda pid: True)
    state = second.read()
    assert state.holder is not None and state.holder.entry.token == "a"
    assert (tmp_path / "http_localhost_11434.json").is_file()


def test_dead_holder_is_dropped_and_written_back(tmp_path):
    store = ServerQueueFile(tmp_path, "k", alive=lambda pid: pid != 1)
    store.transact(lambda s: enqueue(enqueue(s, QueueRequest("dead", pid=1), _T),
                                     QueueRequest("live", pid=2, queue_class=QueueClass.AUTOMATED), _T))
    state = store.read()
    assert [e.token for e in state.waiting] == ["live"]
    on_disk = json.loads((tmp_path / "k.json").read_text(encoding="utf-8"))
    assert [e["token"] for e in on_disk["waiting"]] == ["live"]


def test_unreadable_file_means_an_empty_line(tmp_path):
    (tmp_path / "k.json").write_text("{not json", encoding="utf-8")
    store = ServerQueueFile(tmp_path, "k", alive=lambda pid: True)
    assert store.read().holder is None


def test_servers_do_not_share_a_file(tmp_path):
    a = ServerQueueFile(tmp_path, "http://localhost:11434", alive=lambda pid: True)
    b = ServerQueueFile(tmp_path, "http://localhost:8000", alive=lambda pid: True)
    a.transact(lambda s: enqueue(s, QueueRequest("x", pid=1), _T))
    assert b.read().waiting == ()


def test_default_dir_is_under_the_quodeq_dir(tmp_path):
    assert default_queue_dir({"QUODEQ_DIR": str(tmp_path)}) == tmp_path / "model_server_queue"
