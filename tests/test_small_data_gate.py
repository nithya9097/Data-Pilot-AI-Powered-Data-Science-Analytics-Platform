import multiprocessing as mp
import os
import tempfile
import time
import unittest
from pathlib import Path
from backend.small_data_gate import Busy, SingleWriter

def probe(path, queue):
    try:
        with SingleWriter(path).acquire():
            queue.put("acquired")
    except Busy:
        queue.put("busy")

def holder(path, ready):
    with SingleWriter(path).acquire():
        ready.set()
        time.sleep(60)

@unittest.skipUnless(os.name == "posix", "POSIX flock required")
class GateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "gate"

    def test_same_process_and_exception_release(self):
        gate = SingleWriter(self.path)
        with gate.acquire():
            with self.assertRaises(Busy):
                with gate.acquire(): pass
            with self.assertRaises(Busy):
                with SingleWriter(self.path).acquire(): pass
        with self.assertRaisesRegex(RuntimeError, "boom"):
            with gate.acquire():
                raise RuntimeError("boom")
        with gate.acquire(): pass

    def test_other_process_is_rejected(self):
        ctx = mp.get_context("spawn")
        queue = ctx.Queue()
        with SingleWriter(self.path).acquire():
            p = ctx.Process(target=probe, args=(str(self.path), queue))
            p.start()
            p.join(10)
            if p.is_alive():
                p.terminate()
                p.join(10)
            self.assertEqual(p.exitcode, 0)
            self.assertEqual(queue.get(timeout=2), "busy")
        queue.close()

    def test_terminated_holder_releases(self):
        ctx = mp.get_context("spawn")
        ready = ctx.Event()
        p = ctx.Process(target=holder, args=(str(self.path), ready))
        p.start()
        try:
            self.assertTrue(ready.wait(10))
            with self.assertRaises(Busy):
                with SingleWriter(self.path).acquire(): pass
        finally:
            p.terminate()
            p.join(10)
        self.assertFalse(p.is_alive())
        with SingleWriter(self.path).acquire(): pass

if __name__ == "__main__":
    unittest.main()
