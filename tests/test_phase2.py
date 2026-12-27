"""Phase 2 API, version isolation, script replay and error-path regression coverage."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import sqlalchemy as sa
from fastapi.testclient import TestClient

from backend import phase2, store
from backend.main import app


class Cleaning(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="phase 2 ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        db = sa.create_engine("sqlite:///" + (self.home / "catalog.db").as_posix())
        self.addCleanup(db.dispose)
        self.enterContext(
            patch.multiple(store, HOME=self.home, db=db, check_space=lambda: None)
        )
        self.enterContext(patch.multiple(phase2, drafts={}, tickets={}))
        self.enterContext(patch.dict(os.environ, GROQ_API_KEY="", REDIS_URL=""))
        # Create the Phase 1 catalog and data before migration 002.
        store.migrate()
        self.root = store.ingest(
            "retail", store.ROOT / "data/sample" / "retail_orders.csv"
        )["id"]
        self.c = self.enterContext(TestClient(app, headers={"X-DataPilot": "local"}))

    def upload(self, raw):
        r = self.c.post("/api/upload?name=example.csv", content=raw.encode())
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["id"]

    def post(self, key, action, body, code=200):
        r = self.c.post("/api/clean/" + key + "/" + action, json=body)
        self.assertEqual(r.status_code, code, r.text[:300])
        return r.json()

    def profile(self, key):
        r = self.c.get("/api/clean/" + key + "/profile")
        self.assertEqual(r.status_code, 200, r.text[:300])
        return r.json()

    def save(self, key, recipe):
        token = self.post(key, "preview", recipe)["token"]
        return self.post(key, "save", dict(token=token))["id"]

    def download(self, key, kind):
        url = self.post(key, "download/" + kind, {})["url"]
        result = self.c.get(url)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.c.get(url).status_code, 404)
        return result.content

    def test_migration_and_score(self):
        phase2.migrate()
        info = self.profile(self.root)
        self.assertEqual(
            [info[k] for k in ("n", "missing", "duplicates", "score")],
            [1487, 36, 12, 99.57],
        )
        self.assertGreater(info["flags"], 0)
        self.assertEqual(self.c.get("/").status_code, 200)
        self.assertEqual(len(store.rows()), 1)

    def test_version_undo_redo_and_branch(self):
        original = store.file_for(self.root).read_bytes()
        recipe = {
            "dedup": True,
            "rules": [
                dict(column=n, fill="auto")
                for n in ["Region", "Channel", "Delivery days"]
            ],
        }
        preview = self.post(self.root, "preview", recipe)
        self.assertEqual(preview["after"]["score"], 100)
        self.assertEqual(len(store.rows()), 1)
        key = self.post(self.root, "save", dict(token=preview["token"]))["id"]
        self.post(self.root, "save", dict(token=preview["token"]), 409)
        other = self.save(self.root, {"dedup": True})
        store.db.dispose()
        phase2.migrate()
        history = self.profile(key)["history"]
        self.assertEqual(
            [v["id"] for v in history if v["parent"] == self.root], [key, other]
        )
        self.assertEqual(store.get(key)["nrows"], 1475)
        self.assertEqual(self.profile(other)["missing"], 36)
        self.assertEqual(self.profile(self.root)["missing"], 36)
        self.assertEqual(self.c.delete("/api/datasets/" + self.root).status_code, 409)
        self.assertEqual(self.c.delete("/api/datasets/" + other).status_code, 200)
        self.assertEqual(store.file_for(self.root).read_bytes(), original)
        self.assertEqual(len(self.profile(key)["history"]), 2)

    def test_type_date_and_invalid(self):
        key = self.upload(
            "day,number,active\n31/01/2024,1,yes\nwrong,2,no\n01-02-2024,3,yes\n"
        )
        body = {
            "rules": [
                dict(column="day", kind="dmy"),
                dict(column="number", kind="integer"),
                dict(column="active", kind="boolean"),
            ]
        }
        self.post(key, "preview", body, 422)
        body["rules"][0]["invalid_to_null"] = True
        after = self.post(key, "preview", body)["after"]
        self.assertEqual(after["missing"], 1)
        self.assertIn(["2024-01-31", "1", "true"], after["sample"])
        self.assertIn(["2024-02-01", "3", "true"], after["sample"])
        self.assertEqual(after["columns"][0]["type"], "DATE")

    def test_strict_types_and_empty(self):
        key = self.upload("val,empty,txt\n3.5,,one\n4,,two\n")
        for rule in [
            dict(column="val", kind="integer"),
            dict(column="empty", fill="mode"),
            dict(column="txt", fill="median"),
            dict(column="unknown", fill="auto"),
            dict(column="val", kind="sql"),
        ]:
            self.post(key, "preview", {"rules": [rule]}, 422)
        after = self.post(
            key,
            "preview",
            {
                "rules": [
                    dict(column="empty", kind="text", fill="constant", value="Unknown")
                ]
            },
        )["after"]
        self.assertEqual(after["missing"], 0)

    def test_replacements_and_duplicates(self):
        k = self.upload(
            "City,Price\nHyderabad,100\nHyderabad,200\nHyderbad,100\nChennai,90\n"
        )
        pairs = self.post(k, "fuzzy", dict(column="City"))["pairs"]
        self.assertEqual(pairs[0]["source"], "Hyderbad")
        self.assertEqual(pairs[0]["contexts"], 1)
        self.assertEqual(store.get(k)["nrows"], 4)
        new = self.save(
            k,
            dict(
                rules=[dict(column="City", replacements={"Hyderbad": "Hyderabad"})],
                dedup=True,
            ),
        )
        self.assertEqual(store.get(new)["nrows"], 3)
        self.post(k, "fuzzy", dict(column="Price"), 422)

    def test_imputation_and_whitespace(self):
        k = self.upload("price,city\n1,West\n2,West\n100,East\n,   \n")
        for method, val in [
            ("mean", 103 / 3),
            ("median", 2),
            ("auto", 2),
            ("constant", 5),
        ]:
            rules = [
                dict(column="price", fill=method, value="5"),
                dict(column="city", fill="mode"),
            ]
            new = self.save(k, dict(rules=rules))
            self.assertAlmostEqual(
                store.summary(new, "sum", "price", "")["total"], 103 + val
            )
            self.assertEqual(self.profile(new)["missing"], 0)

    def test_forest_and_iqr(self):
        k = self.upload(
            "a,b\n"
            + "\n".join(f"{i % 5},{i % 7}" for i in range(80))
            + "\n90000,99999\n"
        )
        f = self.post(k, "forest", {"columns": ["a", "b"]})
        self.assertEqual(f["eligible"], 81)
        self.assertIn([90000, 99999], [r["values"] for r in f["examples"]])
        self.assertEqual(self.profile(k)["flags"], 2)
        self.post(k, "forest", {"columns": ["absent"]}, 422)
        self.assertEqual(store.get(k)["nrows"], 81)

    def test_preview_binding_discard_and_expiry(self):
        key = self.upload("name\nJohn\n")
        token = self.post(self.root, "preview", {"dedup": True})["token"]
        self.post(key, "save", dict(token=token), 409)
        path = phase2.drafts[token]["path"]
        self.post(self.root, "discard", dict(token=token))
        self.assertFalse(path.exists())
        token = self.post(key, "preview", {"dedup": True})["token"]
        phase2.drafts[token]["expires"] = 0
        self.post(key, "save", dict(token=token), 409)
        self.assertFalse(list(self.home.glob(".phase2-*")))

    def test_advice_privacy(self):
        self.post(self.root, "advice", {"consent": True}, 409)
        with (
            patch.dict(os.environ, GROQ_API_KEY="fake-key"),
            patch("backend.phase2.httpx.post") as call,
        ):
            call.return_value.json.return_value = {
                "output": [
                    {"content": [dict(type="output_text", text="Review blank cells.")]}
                ]
            }
            self.post(self.root, "advice", {}, 422)
            self.post(self.root, "advice", {"consent": False}, 403)
            call.assert_not_called()
            self.assertEqual(
                self.post(self.root, "advice", {"consent": True})["text"],
                "Review blank cells.",
            )
            payload = json.loads(call.call_args.kwargs["json"]["input"])
            self.assertNotIn("sample", payload)
            self.assertNotIn("South", str(payload))
            self.assertNotIn("R10001", str(payload))
            self.assertNotIn("store", call.call_args.kwargs["json"])
            self.assertEqual(call.call_args.args[0], "https://api.groq.com/openai/v1/responses")
            call.return_value.json.return_value = {}
            self.post(self.root, "advice", {"consent": True}, 502)

    def test_script_replay_and_exports(self):
        key = self.upload('name,qty\n" O\'Brien ",1\n=2+2,3\nBob,\nBob,\n')
        mid = self.save(key, dict(dedup=True, rules=[dict(column="name", trim=True)]))
        end = self.save(
            mid,
            dict(
                rules=[
                    dict(column="qty", fill="median"),
                    dict(column="name", replacements={"O'Brien": "L'Ange"}),
                ]
            ),
        )
        csv = self.download(end, "csv").decode()
        self.assertIn("'=2+2", csv)
        self.assertIn("L'Ange", csv)
        self.assertFalse(list(self.home.glob(".phase2-*.csv")))
        recipe = self.home / "generated.py"
        recipe.write_bytes(self.download(end, "python"))
        original = self.home / "orig.parquet"
        original.write_bytes(self.download(key, "parquet"))
        result = self.home / "replayed.parquet"
        cmd = [sys.executable, str(recipe), str(original), str(result)]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        with store.engine() as con:
            records = lambda path: sorted(con.read_parquet(str(path)).fetchall())
            self.assertEqual(records(result), records(store.file_for(end)))
        self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)

    def test_rollback(self):
        recipe = dict(dedup=True)
        token = self.post(self.root, "preview", recipe)["token"]
        with patch.object(Path, "replace", side_effect=OSError("simulated disk error")):
            with self.assertRaises(OSError):
                phase2.save(self.root, phase2.Token(token=token))
        self.assertEqual(len(store.rows()), 1)
        self.assertEqual(len(list(self.home.glob("*.parquet"))), 1)

    def test_adversarial_headers_and_chains(self):
        key = self.upload(""""A""B",Region
1,East
2,West
""")
        val = self.post(key, "preview", dict(rules=[dict(column='A"B', kind="text")]))
        self.assertEqual(val["after"]["columns"][0]["type"], "VARCHAR")
        self.post(key, "discard", dict(token=val["token"]))
        self.post(
            key,
            "preview",
            dict(
                rules=[
                    dict(
                        column="Region", replacements={"East": "West", "West": "North"}
                    )
                ]
            ),
            422,
        )

    def test_forest_cap_and_date_order(self):
        key = self.upload(
            "amount,label\n"
            + "".join(f"{i},03/04/2025\n" for i in range(5100))
            + "0,invalid\n"
        )
        out = self.post(key, "forest", {"columns": ["amount"]})
        self.assertEqual(out["sample"], 5000)
        for kind, iso in [("mdy", "2025-03-04"), ("dmy", "2025-04-03")]:
            k = self.save(
                key, dict(rules=[dict(column="label", kind=kind, invalid_to_null=True)])
            )
            self.assertIn(iso, [r[1] for r in store.preview(k)])

    def test_practice_fixture(self):
        key = store.ingest("practice", store.ROOT / "examples" / "phase2_practice.csv")[
            "id"
        ]
        before = self.profile(key)
        self.assertEqual(before["score"], 95.5)
        body = {
            "dedup": True,
            "rules": [
                dict(
                    column="City",
                    trim=True,
                    fill="constant",
                    value="Unknown",
                    replacements={"Hyderbad": "Hyderabad"},
                ),
                dict(column="OrderDate", kind="dmy", invalid_to_null=True),
                dict(column="Quantity", fill="auto"),
                dict(column="Sales", fill="median"),
            ],
        }
        end = self.save(key, body)
        after = self.profile(end)
        self.assertEqual(
            (after["n"], after["missing"], after["duplicates"], after["score"]),
            (14, 1, 0, 99),
        )
        self.assertIn("95000", self.download(end, "csv").decode())
