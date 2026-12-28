import asyncio, tempfile, threading, unittest
from pathlib import Path
from starlette.concurrency import run_in_threadpool
from backend.owned_input import OwnedInput, InputAbandoned

class Ownership(unittest.TestCase):
    def test_pending_abandon_skips_work(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "input"
            path.write_bytes(b"x")
            calls = []
            owner = OwnedInput(path, lambda p: calls.append(p))
            owner.abandon()
            owner.abandon()
            self.assertFalse(path.exists())
            with self.assertRaises(InputAbandoned):
                owner()
            self.assertEqual(calls, [])
    def test_success_and_error_cleanup(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "input"
            path.write_bytes(b"x")
            owner = OwnedInput(path, lambda p: p.read_bytes())
            self.assertEqual(owner(), b"x")
            self.assertFalse(path.exists())
            owner.abandon()
            path.write_bytes(b"x")
            def fail(p):
                raise ValueError("failure")
            owner = OwnedInput(path, fail)
            with self.assertRaises(ValueError):
                owner()
            self.assertFalse(path.exists())

class AsyncOwnership(unittest.IsolatedAsyncioTestCase):
    async def test_cancel_started_worker_keeps_input_until_done(self):
        started, finish, done = threading.Event(), threading.Event(), threading.Event()
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "input"
            path.write_bytes(b"x")
            def operation(p):
                started.set()
                finish.wait(10)
                return p.read_bytes()
            owner = OwnedInput(path, operation)
            def work():
                try:
                    return owner()
                finally:
                    done.set()
            async def request():
                try:
                    return await run_in_threadpool(work)
                finally:
                    owner.abandon()
            task = asyncio.create_task(request())
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 5))
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
                self.assertTrue(path.exists())
            finally:
                finish.set()
                self.assertTrue(await asyncio.to_thread(done.wait, 5))
            self.assertFalse(path.exists())
