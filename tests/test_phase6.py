import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sqlalchemy as sa
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from backend import reports, store
from backend.main import app

class ReportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="datapilot_reports_")
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        db = sa.create_engine("sqlite:///" + (home / "catalog.db").as_posix())
        self.addCleanup(db.dispose)
        self.enterContext(patch.multiple(store, HOME=home, db=db, check_space=lambda: None))
        self.client = self.enterContext(TestClient(app, headers={"X-DataPilot": "local"}))
        path = home / "raw.parquet"
        sql = "SELECT " + ", ".join(f"i AS c{n}" for n in range(25)) + " FROM range(120) t(i)"
        with store.engine() as con:
            con.sql(sql).write_parquet(str(path))
        self.key = store.ingest("PRIVATE_DATA_FILE", path)["id"]
        path.unlink()

    def test_xlsx_page(self):
        r = self.client.get(f"/api/reports/{self.key}/xlsx?page=1")
        self.assertEqual(r.status_code, 200, r.text)
        rows = list(load_workbook(io.BytesIO(r.content)).active.values)
        self.assertIn(("Field page (1-based)", "2"), rows)
        self.assertIn(("Field", "c24"), rows)
        r = self.client.get(f"/api/reports/{self.key}/pdf?page=1")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.content.startswith(b"%PDF-"))
        cell = load_workbook(io.BytesIO(reports.excel([("x", "=1+1")]))).active["B1"]
        self.assertEqual((cell.value, cell.data_type), ("=1+1", "s"))
        self.assertEqual(r.headers["content-type"], "application/pdf")
        self.assertEqual(self.client.get(f"/api/reports/{self.key}/csv").status_code, 422)
        self.assertEqual(self.client.get(f"/api/reports/{self.key}/xlsx?page=-1").status_code, 422)
