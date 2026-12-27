"""Run from the repository root. All test data is isolated from the user's catalog."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import sqlalchemy as sa
from fastapi.testclient import TestClient

from backend import store
from backend.main import app


class TestStudio(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="test data ")
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        engine = sa.create_engine("sqlite:///" + (root / "catalog.db").as_posix())
        self.addCleanup(engine.dispose)
        self.enterContext(
            patch.multiple(store, HOME=root, db=engine, check_space=lambda: None)
        )
        self.enterContext(patch.dict(os.environ, OPENAI_API_KEY="", REDIS_URL=""))
        self.client = self.enterContext(
            TestClient(app, headers={"X-DataPilot": "local"})
        )
        self.key = self.upload(
            "test.csv", b"Region,Sales\nSouth,110\nSouth,20\nNorth,70\n"
        )["id"]

    def upload(self, name, raw):
        r = self.client.post("/api/upload", params={"name": name}, content=raw)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_reopen(self):
        store.db.dispose()
        store.migrate()
        self.assertEqual(self.client.get("/api/datasets").json()[0]["nrows"], 3)
        self.assertEqual(len(self.client.get("/api/preview/" + self.key).json()), 3)
        self.assertEqual(
            self.client.delete("/api/datasets/" + self.key).status_code, 200
        )
        self.assertFalse(store.file_for(self.key).exists())

    def test_summary(self):
        s = self.client.post(
            "/api/summary/" + self.key,
            json=dict(op="sum", metric="Sales", group="Region"),
        )
        self.assertEqual(s.json()["points"][0], ["South", 130])
        self.assertEqual(s.json()["total"], 200)

    def test_parquet(self):
        raw = store.file_for(self.key).read_bytes()
        self.assertEqual(self.upload("demo.parquet", raw)["nrows"], 3)
    def test_retail_csv_rows(self):
        raw = (store.ROOT / "data" / "sample" / "retail_orders.csv").read_bytes()
        self.assertEqual(self.upload("retail.csv", raw)["nrows"], 1487)
    def test_malformed_csv_rejected(self):
        r = self.client.post("/api/upload", params={"name": "bad.csv"}, content=b"a,b\n1,2\n3,4,5\n")
        self.assertEqual(r.status_code, 400)

    def test_guards(self):
        self.assertEqual(
            self.client.post(
                "/api/summary/" + self.key, json=dict(op="sum", metric="Bad")
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post("/api/upload?name=test.zip", content=b"no").status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                "/api/ai/" + self.key, json={"text": "sum Sales"}
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.get(
                "/api/datasets", headers={"X-DataPilot": "bad"}
            ).status_code,
            403,
        )

    def test_plan(self):
        with (
            patch.dict(os.environ, OPENAI_API_KEY="dummy"),
            patch("backend.chat.request_plan") as call,
        ):
            resp = self.client.post(
                "/api/ai/" + self.key, json={"text": "sales by region"}
            )
            self.assertEqual(resp.status_code, 200)
            self.assertIn("token", resp.json())
            self.assertNotIn("South", resp.json()["payload"]["input"])
            self.assertNotIn("total", resp.json())
            call.assert_not_called()
            from backend.chat_sql import Plan

            call.return_value = Plan(
                op="sum",
                metric="Sales",
                group="Region",
                filters=[],
                order="desc",
                limit=20,
            )
            route = "/api/chat/" + self.key
            proposal = self.client.post(
                route + "/generate", json=dict(token=resp.json()["token"], consent=True)
            )
            self.assertEqual(proposal.status_code, 200)
            result = self.client.post(
                route + "/execute",
                json=dict(token=proposal.json()["token"], approved=True),
            )
            self.assertEqual(sum(row[1] for row in result.json()["rows"]), 200)
            call.assert_called_once()

    def test_demo(self):
        key = self.client.post("/api/demo").json()["id"]
        self.assertEqual(
            store.summary(key, "sum", "sales", "region")["total"], 2899500000
        )
