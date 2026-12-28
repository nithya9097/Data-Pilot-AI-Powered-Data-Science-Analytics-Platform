"""Single-use input ownership for synchronous work. Not a quota or admission gate."""
import threading
from pathlib import Path

class InputAbandoned(RuntimeError):
    pass

class OwnedInput:
    def __init__(self, path, operation):
        self.path = Path(path)
        self.operation = operation
        self._lock = threading.Lock()
        self._state = "pending"

    def __call__(self):
        with self._lock:
            if self._state != "pending":
                raise InputAbandoned("input no longer pending")
            self._state = "running"
        try:
            return self.operation(self.path)
        finally:
            try:
                self.path.unlink(missing_ok=True)
            finally:
                with self._lock:
                    self._state = "finished"

    def abandon(self):
        with self._lock:
            if self._state == "pending":
                self._state = "abandoned"
                self.path.unlink(missing_ok=True)
