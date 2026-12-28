import asyncio
import os
import tempfile
import unittest
from pathlib import Path

from backend.small_data_asgi import Admission
from backend.small_data_gate import Busy, SingleWriter


@unittest.skipUnless(os.name == "posix", "POSIX flock required")
class AdmissionTests(unittest.IsolatedAsyncioTestCase):
    async def test_stream_lifetime_and_cancellation(self):
        with tempfile.TemporaryDirectory() as root:
            gate = SingleWriter(Path(root) / "gate")
            started = asyncio.Event()
            resume = asyncio.Event()
            sent = []
            async def record(message):
                sent.append(message)
            async def app(scope, receive, send):
                await send({"type": "http.response.start", "status": 200, "headers": []})
                await send({"type": "http.response.body", "body": b"done"})
                started.set()
                await resume.wait()
            wrapped = Admission(app, gate)
            first = asyncio.create_task(wrapped({"type": "http"}, None, record))
            await asyncio.wait_for(started.wait(), 5)
            blocked = []
            async def record_blocked(message):
                blocked.append(message)
            await wrapped({"type": "http"}, None, record_blocked)
            self.assertEqual(blocked[0]["status"], 503)
            self.assertEqual(blocked[1]["type"], "http.response.body")
            self.assertFalse(first.done())
            resume.set()
            await first
            with gate.acquire():
                pass
            started.clear()
            resume.clear()
            first = asyncio.create_task(wrapped({"type": "http"}, None, record))
            await asyncio.wait_for(started.wait(), 5)
            first.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await first
            with gate.acquire():
                pass

    async def test_app_busy_propagates_and_non_http_bypasses(self):
        with tempfile.TemporaryDirectory() as root:
            gate = SingleWriter(Path(root) / "gate")
            async def bad(scope, receive, send):
                raise Busy("from application")
            wrapped = Admission(bad, gate)
            with self.assertRaises(Busy):
                await wrapped({"type": "http"}, None, None)
            called = []
            async def other(scope, receive, send):
                called.append(scope["type"])
            with gate.acquire():
                await Admission(other, gate)({"type": "lifespan"}, None, None)
            self.assertEqual(called, ["lifespan"])


if __name__ == "__main__":
    unittest.main()
