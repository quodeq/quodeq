"""RunLifecycleContext's model-server wait: shown in status.json while the run waits in line.

A mixin, like the job monitor's, so the lifecycle stays within its size
limit. ``RunLifecycleContext.__init__`` owns the attributes declared here.
"""
from __future__ import annotations

from collections.abc import Callable

from quodeq.analysis._run_lifecycle_support import StatusWriter
from quodeq.core.run.queue_wait import QueueWait
from quodeq.core.run.state import TERMINAL_STATES, RunState


class QueueWaitMixin:
    """``set_queue_wait`` for the lifecycle; the run's state and phase stay as they are."""

    _status: StatusWriter
    _current_state: RunState
    _write: Callable[[RunState], None]

    def set_queue_wait(self, wait: QueueWait | None) -> None:
        """Publish where the run waits for the model server (None: it holds it now).

        Never on a run that has ended: a cancel while waiting has already
        written the terminal status (and its exit reason), and the lease
        clears the wait as it leaves the line, after that write.
        """
        self._status.queue_wait = wait
        if self._current_state not in TERMINAL_STATES:
            self._write(self._current_state)
