"""Phase 3 regression tests use their own SQLite database and private Parquet files."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import sqlalchemy as sa
from fastapi.testclient import TestClient

from backend import store
from backend.main import app


class EdaTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="datapilot eda ")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        db = sa.create_engine("sqlite:///" + (self.home / "catalog.db").as_posix())
        self.addCleanup(db.dispose)
        self.enterContext(
            patch.multiple(store, HOME=self.home, db=db, check_space=lambda: None)
        )
        self.enterContext(patch.dict(os.environ, GROQ_API_KEY="", REDIS_URL=""))
        self.client = self.enterContext(
            TestClient(app, headers={"X-DataPilot": "local"})
        )

    def materialize(self, sql):
        path = self.home / "raw.parquet"
        with store.engine() as con:
            con.sql(sql).write_parquet(str(path))
        result = store.ingest("PRIVATE_DATA_FILE", path)["id"]
        path.unlink()
        return result

    def get(self, key, suffix=""):
        r = self.client.get("/api/eda/" + key + suffix)
        self.assertEqual(r.status_code, 200, r.text[:200])
        json.dumps(r.json(), allow_nan=False)
        return r.json()

    def test_zero_rows_and_ingestion_guard(self):
        # Phase 1 rejects empty imports. Test a zero-row physical file as a defensive case.
        key = self.materialize("SELECT 1 x,'word' label")
        f = store.file_for(key)
        f.unlink()
        with store.engine() as con:
            con.sql("SELECT 1 x,'word' label WHERE false").write_parquet(str(f))
        p = self.get(key)
        self.assertEqual((p["rows"], p["analyzed"], p["pairs"]), (0, 0, []))
        self.assertTrue(all(c["used"] == 0 for c in p["fields"]))
        self.assertEqual(
            self.client.post(
                "/api/upload?name=empty.csv", content=b"a,b\n"
            ).status_code,
            400,
        )

    def test_all_missing_and_non_finite(self):
        p = self.get(
            self.materialize("""select * from (values
            ('NaN'::DOUBLE,NULL::varchar),('Infinity','   '),('-Infinity',''),(NULL,NULL)) t(amount,label)""")
        )
        self.assertEqual(p["missing"], 8)
        self.assertFalse(p["axes"])
        self.assertEqual(p["suggestions"], [{"chart": "missing"}])
        self.assertNotIn("stats", p["fields"][0])

    def test_constant_numeric_and_singleton(self):
        for n in [1, 20]:
            p = self.get(self.materialize(f"select 12 x,'OK' status from range({n})"))
            col = p["fields"][0]
            self.assertEqual(col["stats"]["median"], 12)
            self.assertEqual(col["stats"]["std"], None if n == 1 else 0)
            self.assertEqual(col["bins"], [])
            self.assertEqual(p["axes"], [])

    def test_mixed_text_and_dates(self):
        p = self.get(
            self.materialize("""select * from (values
            ('42',10,DATE '2025-01-01'),('ten',12,DATE '2025-01-03'),('42',14,NULL))
             t(mixed,amount,day_col)""")
        )
        label, val, day = p["fields"]
        self.assertEqual(label["top"], [["42", 2], ["ten", 1]])
        self.assertEqual(
            day["periods"], [["2025-01-01", 1], ["2025-01-02", 0], ["2025-01-03", 1]]
        )
        self.assertAlmostEqual(val["stats"]["std"], 2)
        self.assertAlmostEqual(val["stats"]["q1"], 11)
        self.assertEqual(sum(b[2] for b in val["bins"]), 3)
        self.assertEqual(p["missing"], 1)

    def test_nonnumeric_ties_category_limit_and_long_text(self):
        p = self.get(
            self.materialize("""SELECT (i%2=0) available,chr(65+cast(i%12 as int)) city,
                  repeat('x',1000) details FROM range(36) t(i)""")
        )
        self.assertFalse(p["axes"])
        self.assertEqual(len(p["fields"][1]["top"]), 10)
        self.assertEqual(p["fields"][1]["top"][0], ["A", 3])
        self.assertEqual(p["fields"][1]["other"], 6)
        self.assertEqual(p["fields"][2]["used"], 0)
        self.assertEqual(p["fields"][2]["missing"], 0)

    def test_pairwise_complete_and_unusable_pairs(self):
        p = self.get(
            self.materialize(
                """SELECT * FROM (VALUES (1,8,1),(2,6,1),(3,4,NULL),(4,NULL,2),(NULL,2,3)) t(a,b,c)"""
            )
        )
        ab, ac, bc = p["pairs"]
        self.assertEqual(ab["n"], 3)
        self.assertAlmostEqual(ab["r"], -1)
        self.assertEqual(ac["n"], 3)
        self.assertEqual(bc["n"], 3)
        p = self.get(
            self.materialize(
                "SELECT * FROM (VALUES (1,NULL),(2,0),(3,0),(NULL,1)) t(a,b)"
            )
        )
        self.assertIsNone(p["pairs"][0]["r"])

    def test_quoted_headers_and_guardrails(self):
        key = self.materialize(
            """SELECT 1 AS "A""B",2 AS "pos",3 AS "order",4 AS "c0" """
        )
        p = self.get(key)
        self.assertEqual(p["fields"][0]["name"], 'A"B')
        url = "/api/eda/" + key
        self.assertEqual(
            self.client.get(url, headers={"X-DataPilot": "other"}).status_code, 403
        )
        self.assertEqual(
            self.client.get(url, headers={"Host": "external.invalid"}).status_code, 400
        )
        self.assertEqual(self.client.get("/api/eda/invalid").status_code, 404)
        for extra in (
            "?page=-1",
            "?page=1",
            "/points?a=0&b=0",
            "/points?a=-1&b=1",
            "/points?a=1&b=6",
        ):
            self.assertEqual(self.client.get(url + extra).status_code, 422)

    def test_wide_dataset(self):
        key = self.materialize(
            "SELECT "
            + ",".join(f"i+{j} AS f{j}" for j in range(29))
            + " FROM range(10) t(i)"
        )
        p = self.get(key)
        self.assertEqual((p["pages"], len(p["fields"]), len(p["pairs"])), (2, 24, 28))
        self.assertEqual(self.get(key, "?page=1")["fields"][0]["name"], "f24")

    def test_large_reproducible_and_full_missing(self):
        key = self.materialize("""SELECT i AS order_id, i x, i*2 y,
         CASE WHEN i%5=0 THEN NULL ELSE i END z FROM range(50000) t(i)""")
        p = self.get(key)
        store.db.dispose()
        self.assertEqual(p, self.get(key))
        self.assertEqual(p["axes"], [1, 2, 3])
        self.assertEqual(
            (p["analyzed"], p["rows"], p["missing"]), (10000, 50000, 10000)
        )
        self.assertGreater(p["fields"][1]["stats"]["max"], 45000)
        pts = self.get(key, "/points?a=1&b=2")
        self.assertEqual(pts, self.get(key, "/points?a=1&b=2"))
        self.assertEqual((pts["paired"], len(pts["points"])), (10000, 400))
        self.assertTrue(all(y == 2 * x for x, y in pts["points"]))

    def test_advice_consent_and_privacy(self):
        key = self.materialize(
            "SELECT i confidential_amount, 'DO_NOT_SEND' secret_label FROM range(6) t(i)"
        )
        url = "/api/eda/" + key + "/suggest"
        body = {"consent": True, "page": 0}
        self.assertEqual(self.client.post(url, json=body).status_code, 409)
        with (
            patch.dict(os.environ, GROQ_API_KEY="fake-key"),
            patch("backend.eda.httpx.Client") as mock,
        ):
            p = self.get(key)
            for req in (
                {"page": 0},
                {"consent": False, "page": 0},
                dict(body, prompt="raw"),
                dict(body, consent="true"),
            ):
                self.assertIn(self.client.post(url, json=req).status_code, (403, 422))
            mock.assert_not_called()
            post = mock.return_value.__enter__.return_value.post

            def answer(obj):
                post.return_value.json.return_value = {
                    "output": [
                        {"content": [{"type": "output_text", "text": json.dumps(obj)}]}
                    ]
                }
                return self.client.post(url, json=body)

            r = answer(dict(choice=0, why="View the distribution."))
            self.assertEqual(r.json()["chart"], p["suggestions"][0])
            sent = post.call_args.kwargs["json"]
            self.assertEqual(json.loads(sent["input"]), p["aiInput"])
            for name in (
                "secret_label",
                "confidential_amount",
                "DO_NOT_SEND",
                "PRIVATE_DATA_FILE",
                "fake-key",
                key,
            ):
                self.assertNotIn(name, json.dumps(sent))
            self.assertNotIn("store", sent)
            self.assertEqual(post.call_args.args[0], "https://api.groq.com/openai/v1/responses")
            for obj in (
                dict(choice=-1, why="bad"),
                dict(choice=0, why="bad", sql="x"),
                dict(choice=True, why="bad"),
            ):
                self.assertEqual(answer(obj).status_code, 502)

    def test_clean_version_is_separate(self):
        key = self.materialize("select * from (values (1),(1),(2)) t(a)")
        original = self.get(key)
        preview = self.client.post(
            "/api/clean/" + key + "/preview", json={"dedup": True}
        ).json()
        new = self.client.post(
            "/api/clean/" + key + "/save", json={"token": preview["token"]}
        ).json()["id"]
        self.assertEqual(self.get(new)["rows"], 2)
        self.assertEqual(original, self.get(key))
        self.assertEqual(self.client.delete("/api/datasets/" + key).status_code, 409)

    def test_csv_upload_roundtrip(self):
        data = b"City,Amount\nHyderabad,22\nDelhi,33\nPune,44\n"
        r = self.client.post("/api/upload?name=mixed.csv", content=data)
        self.assertEqual(r.status_code, 200, r.text[:200])
        self.assertEqual(self.get(r.json()["id"])["rows"], 3)
        self.assertEqual(
            self.client.post(
                "/api/upload?name=broken.csv", content=b"one,two\n1,2\n3\n"
            ).status_code,
            400,
        )
