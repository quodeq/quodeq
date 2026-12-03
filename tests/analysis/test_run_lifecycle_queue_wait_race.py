"""A wait cleared on the pool thread wins over a status payload the main thread built just before."""
import threading
from pathlib import Path

from quodeq.analysis.run_lifecycle import LifecycleDeps, RunLifecycleContext
from quodeq.core.run.queue_wait import QueueWait
from quodeq.core.run.state import RunStatus

_WAIT = QueueWait(server="http://localhost:11434", ahead=1, aside=True, since="s")


def test_the_clear_lands_after_a_write_already_in_progress(tmp_path: Path) -> None:
    written: list[RunStatus] = []
    in_write, release, cleared = threading.Event(), threading.Event(), threading.Event()

    def slow_write(_run_dir: Path, status: RunStatus) -> None:
        if status.phase == "scoring" and not in_write.is_set():  # the main thread's write, wait still shown
            in_write.set()
            release.wait(5)
        written.append(status)
        if status.queue_wait is None and in_write.is_set():
            cleared.set()

    with RunLifecycleContext(
        run_dir=tmp_path, job_id="j1", dimensions=["a"], deps=LifecycleDeps(write_status=slow_write),
    ) as lifecycle:
        lifecycle.set_queue_wait(_WAIT)
        main = threading.Thread(target=lifecycle.set_phase, args=("scoring",))
        main.start()
        assert in_write.wait(5)
        clear = threading.Thread(target=lifecycle.set_queue_wait, args=(None,))
        clear.start()
        # Without the lock the clear lands now, before the main thread's
        # older payload; with it, the clear waits for that write to finish.
        assert not cleared.wait(0.5)
        release.set()
        main.join(5)
        clear.join(5)
        assert written[-1].queue_wait is None
