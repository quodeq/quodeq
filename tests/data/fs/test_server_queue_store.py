"""The model-server line on disk: atomic changes, stale entries dropped, failed reads never written."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from quodeq.core.run.server_queue import QueueClass, QueueRequest, enqueue, try_acquire
from quodeq.data.fs.server_queue_store import QueueReadError, ServerQueueFile, default_queue_dir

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


def test_damaged_file_raises_and_is_left_as_it_is(tmp_path):
    (tmp_path / "k.json").write_text("{not json", encoding="utf-8")
    store = ServerQueueFile(tmp_path, "k", alive=lambda pid: True)
    with pytest.raises(QueueReadError, match="delete it"):
        store.transact(lambda s: enqueue(s, QueueRequest("b", pid=2), _T))
    assert (tmp_path / "k.json").read_text(encoding="utf-8") == "{not json"


def test_a_failed_read_never_wipes_the_holder(tmp_path, monkeypatch):
    store = ServerQueueFile(tmp_path, "k", alive=lambda pid: True)
    store.transact(lambda s: try_acquire(enqueue(s, QueueRequest("a", pid=1), _T), "a", _T))
    real_read = Path.read_text

    def refused(self, *args, **kwargs):
        if self.name == "k.json":
            raise PermissionError("in use by another process")
        return real_read(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", refused)
    with pytest.raises(QueueReadError):
        store.transact(lambda s: try_acquire(enqueue(s, QueueRequest("b", pid=2), _T), "b", _T))
    monkeypatch.setattr(Path, "read_text", real_read)
    state = store.read()
    assert state.holder is not None and state.holder.entry.token == "a" and state.waiting == ()


def test_servers_do_not_share_a_file(tmp_path):
    a = ServerQueueFile(tmp_path, "http://localhost:11434", alive=lambda pid: True)
    b = ServerQueueFile(tmp_path, "http://localhost:8000", alive=lambda pid: True)
    a.transact(lambda s: enqueue(s, QueueRequest("x", pid=1), _T))
    assert b.read().waiting == ()


def test_default_dir_is_under_the_quodeq_dir(tmp_path):
    assert default_queue_dir({"QUODEQ_DIR": str(tmp_path)}) == tmp_path / "model_server_queue"
