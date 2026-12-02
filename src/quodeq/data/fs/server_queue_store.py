"""The model-server line on disk: one JSON file per server, changed only under a file lock.

``<queue_dir>/<server>.json`` holds the line (``core/run/server_queue``) and
``<server>.lock`` is the lock every quodeq process on the machine takes
before it reads or changes it. Each change drops the entries of processes
that are gone first, so a run that crashed or was killed never blocks the
server. The liveness probe is ``shared.process.is_pid_alive``, which does
not use ``os.kill(pid, 0)`` on Windows (that sends Ctrl+C to the console).

A line that cannot be read is never written back: a failed read raises
:class:`QueueReadError` and the file stays as it is, so a passing read error
(Windows refuses a read while another process replaces the file) can never
wipe out the run that holds the server.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path

from quodeq.core.run.server_queue import QueueState, drop_dead, state_from_dict, state_to_dict
from quodeq.data.fs.run_artifacts import replace_json_file
from quodeq.data.locking import get_file_lock
from quodeq.shared.env_paths import get_quodeq_dir
from quodeq.shared.process import is_pid_alive

QUEUE_DIRNAME = "model_server_queue"
_UNSAFE = re.compile(r"[^A-Za-z0-9]+")


def default_queue_dir(env: dict[str, str] | None = None) -> Path:
    """``<quodeq dir>/model_server_queue``: shared by every quodeq run of this user."""
    return get_quodeq_dir(env) / QUEUE_DIRNAME


def _file_stem(key: str) -> str:
    return _UNSAFE.sub("_", key).strip("_") or "server"


class QueueReadError(OSError):
    """The line's file exists but could not be read or parsed; nothing was changed."""


class ServerQueueFile:
    """One server's line, read and changed atomically across processes."""

    def __init__(self, queue_dir: Path, key: str, *, alive: Callable[[int], bool] = is_pid_alive) -> None:
        stem = _file_stem(key)
        self.key = key
        self._path = queue_dir / f"{stem}.json"
        self._lock_path = queue_dir / f"{stem}.lock"
        self._alive = alive
        self._lock = get_file_lock()

    def _read(self) -> QueueState:
        try:
            raw = self._path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return QueueState()
        except OSError as exc:
            raise QueueReadError(f"Could not read the model-server queue {self._path}: {exc}") from exc
        try:
            return state_from_dict(json.loads(raw))
        except ValueError as exc:
            # Writes replace the file whole under the lock, so this is damage, not a race.
            raise QueueReadError(
                f"The model-server queue {self._path} is damaged; delete it to reset the line"
            ) from exc

    def transact(self, change: Callable[[QueueState], QueueState]) -> QueueState:
        """Apply *change* to the line under the lock, after dropping dead entries; return the result."""
        self._lock_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self._lock_path, "a+", encoding="utf-8") as handle:
            self._lock.acquire(handle)
            try:
                before = self._read()
                after = change(drop_dead(before, self._alive))
                if after != before:
                    replace_json_file(self._path, state_to_dict(after), indent=2)
                return after
            finally:
                self._lock.release(handle)

    def read(self) -> QueueState:
        """The line as it is now, dead entries dropped (written back when any were)."""
        return self.transact(lambda state: state)
