import unittest
from fastapi.testclient import TestClient
from backend.app.main import app

class LayoutTests(unittest.TestCase):
    def test_dashboard_assets(self):
        client = TestClient(app)
        for path in ("/", "/ui/app.js", "/ui/style.css"):
            self.assertEqual(client.get(path).status_code, 200)