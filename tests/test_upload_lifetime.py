import asyncio
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from starlette.requests import Request
from backend import main

class UploadLifetime(unittest.IsolatedAsyncioTestCase):
    async def test_cancel_keeps_input_until_worker_finishes(self):
        started = threading.Event()
        finish = threading.Event()
        done = threading.Event()
        paths = []
        with tempfile.TemporaryDirectory() as root:
            async def receive():
                return {"type": "http.request", "body": b"hello", "more_body": False}
            request = Request({"type": "http", "method": "POST", "path": "/api/upload", "headers": []}, receive)
            def ingest(name, path):
                paths.append(Path(path))
                started.set()
                try:
                    finish.wait(10)
                finally:
                    done.set()
                return {"ok": True}
            with patch.object(main.store, "HOME", Path(root)), patch.object(main.store, "check_space"), patch.object(main.store, "ingest", ingest):
                task = asyncio.create_task(main.upload(request, "input.csv"))
                try:
                    self.assertTrue(await asyncio.to_thread(started.wait, 5))
                    task.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await task
                    self.assertTrue(paths[0].exists(), "input removed while worker still running")
                finally:
                    finish.set()
                    await asyncio.to_thread(done.wait, 5)
                for _ in range(100):
                    if not paths[0].exists():
                        break
                    await asyncio.sleep(0.01)
                self.assertFalse(paths[0].exists())
