import asyncio, tempfile, threading, unittest
from pathlib import Path
from starlette.concurrency import run_in_threadpool
from backend.small_data_gate import SingleWriter, Busy
from backend.small_data_asgi import Admission

class CancelSafety(unittest.IsolatedAsyncioTestCase):
    @unittest.expectedFailure
    async def test_gate_outlives_cancelled_worker(self):
        started, finish, done = threading.Event(), threading.Event(), threading.Event()
        def worker():
            started.set()
            try:
                finish.wait(10)
            finally:
                done.set()
        async def app(scope, receive, send):
            await run_in_threadpool(worker)
        with tempfile.TemporaryDirectory() as root:
            gate = SingleWriter(Path(root) / "gate")
            task = asyncio.create_task(Admission(app, gate)({"type": "http"}, None, None))
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 5))
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
                self.assertFalse(done.is_set())
                with self.assertRaises(Busy):
                    with gate.acquire():
                        pass
            finally:
                finish.set()
                await asyncio.to_thread(done.wait, 5)

class WorkerHeld(unittest.IsolatedAsyncioTestCase):
    async def test_worker_keeps_gate_after_await_cancel(self):
        started, finish, done = threading.Event(), threading.Event(), threading.Event()
        with tempfile.TemporaryDirectory() as root:
            gate = SingleWriter(Path(root) / "gate")
            def worker():
                try:
                    with gate.acquire():
                        started.set()
                        finish.wait(10)
                finally:
                    done.set()
            task = asyncio.create_task(run_in_threadpool(worker))
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 5))
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
                self.assertFalse(done.is_set())
                with self.assertRaises(Busy):
                    with gate.acquire():
                        pass
            finally:
                finish.set()
                self.assertTrue(await asyncio.to_thread(done.wait, 5))
            with gate.acquire():
                pass
