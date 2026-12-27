import tempfile, unittest
from unittest.mock import patch
from scripts.verify_phase4_ui import RetryTemporaryDirectory
class CleanupTests(unittest.TestCase):
    def test_transient_permission_error_is_retried(self):
        folder = object.__new__(RetryTemporaryDirectory)
        with patch.object(tempfile.TemporaryDirectory, "cleanup", side_effect=[PermissionError(), None]) as cleanup, patch("scripts.verify_phase4_ui.time.sleep") as sleep:
            
            folder.cleanup()
            self.assertEqual(cleanup.call_count, 2)
            sleep.assert_called_once_with(0.25)
            cleanup.side_effect = PermissionError()
            with self.assertRaises(PermissionError): folder.cleanup()
            self.assertEqual(cleanup.call_count, 22); self.assertEqual(sleep.call_count, 20)