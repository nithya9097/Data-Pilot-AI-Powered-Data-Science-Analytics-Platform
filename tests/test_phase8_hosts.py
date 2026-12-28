import os
import subprocess
import sys
import unittest
from pathlib import Path

class HostTests(unittest.TestCase):
    def test_azure_host_reaches_classic(self):
        env = os.environ.copy()
        env["WEBSITE_HOSTNAME"] = "staging.azurewebsites.net"
        probe = "from fastapi.testclient import TestClient; from backend.main import app; from backend.app.main import app as classic; hosts = ('staging.azurewebsites.net', 'testserver', 'evil.example'); results = [[TestClient(a).get('/', headers={'host': h}).status_code for h in hosts] for a in (app, classic)]; assert results == [[200, 200, 400], [200, 200, 400]], results"
        result = subprocess.run([sys.executable, "-c", probe], cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
