"""Advisory single-host gate. All participants must use the same persistent lock file."""
import threading
from contextlib import contextmanager
from pathlib import Path

class Busy(Exception):
    """Another operation holds the gate."""

class SingleWriter:
    def __init__(self, lock_path):
        self.path = Path(lock_path)
        self.local = threading.Lock()

    @contextmanager
    def acquire(self):
        if not self.local.acquire(blocking=False):
            raise Busy("Another operation is running.")
        handle = None
        try:
            import fcntl
            self.path.parent.mkdir(parents=True, exist_ok=True)
            handle = self.path.open("a+b")
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise Busy("Another operation is running.") from exc
            yield
        finally:
            try:
                if handle is not None:
                    handle.close()
            finally:
                self.local.release()
