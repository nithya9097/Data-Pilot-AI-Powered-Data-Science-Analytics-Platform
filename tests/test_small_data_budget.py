import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from backend.small_data_budget import CapacityExceeded, check_capacity, measure_tree

class BudgetTests(unittest.TestCase):
    def test_estimate_and_headroom(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "data").write_bytes(b"x" * 5000)
            used = measure_tree(root)
            self.assertGreaterEqual(used, 4096 + 8192 + 4096)
            with patch("backend.small_data_budget.shutil.disk_usage", return_value=SimpleNamespace(free=100)):
                self.assertEqual(check_capacity(root, used + 100, 50, 50), used)
                with self.assertRaises(CapacityExceeded): check_capacity(root, used + 99, 50, 50)
            with patch("backend.small_data_budget.shutil.disk_usage", return_value=SimpleNamespace(free=99)):
                with self.assertRaises(CapacityExceeded): check_capacity(root, used + 100, 50, 50)
            with self.assertRaises(ValueError): check_capacity(root, 1, -1, 0)
            with patch("backend.small_data_budget.os.scandir", side_effect=PermissionError("no")):
                with self.assertRaises(PermissionError): check_capacity(root, 100000, 0, 0)

    @unittest.skipUnless(os.name == "posix", "symlink test")
    def test_symlink_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "link").symlink_to(root, target_is_directory=True)
            with self.assertRaises(ValueError): measure_tree(root)

if __name__ == "__main__":
    unittest.main()
