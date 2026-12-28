import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import sqlalchemy as sa
from fastapi.testclient import TestClient

from backend import store
from backend.main import app

class MlTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="datapilot_ml_")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        db = sa.create_engine("sqlite:///" + (self.home / "catalog.db").as_posix())
        self.addCleanup(db.dispose)
        self.enterContext(patch.multiple(store, HOME=self.home, db=db, check_space=lambda: None))
        self.client = self.enterContext(TestClient(app, headers={"X-DataPilot": "local"}))
        path = self.home / "raw.parquet"
        with store.engine() as con:
            con.sql("SELECT i AS x, i % 2 AS label, i * 2 AS y, DATE '2024-01-01' AS d FROM range(120) t(i)").write_parquet(str(path))
        self.key = store.ingest("PRIVATE_DATA_FILE", path)["id"]
        path.unlink()

    def compare(self, task, target, features, **extra):
        body = dict(task=task, target=target, features=features, **extra)
        return self.client.post(f"/api/ml/{self.key}/compare", json=body)

    def test_classification_and_regression(self):
        for task, target in (("classification", "label"), ("regression", "y")):
            response = self.compare(task, target, ["x"])
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["sampled_rows"], 120)
            result = response.json()
            self.assertEqual((result["task"], result["target"], result["features"]), (task, target, ["x"]))
            self.assertEqual(result["train"] + result["test"], 120)
            scores = result["scores"]
            self.assertEqual(len(scores), 3)
            self.assertTrue(all(len(s) == 3 and all(-float("inf") < v < float("inf") for v in s[1:]) for s in scores))
            self.assertTrue(all(0 <= s[1] <= 1 and 0 <= s[2] <= 1 for s in scores) if task == "classification" else all(s[1] >= 0 for s in scores))
            self.assertEqual([s[1] for s in scores], sorted((s[1] for s in scores), reverse=task == "classification"))
            if task == "classification":
                self.assertAlmostEqual(next(s[1] for s in scores if s[0] == "Majority baseline"), 0.5)
            else:
                self.assertLess(next(s[1] for s in scores if s[0] == "Ridge regression"), 2)

    def test_regression_scores_follow_target_scale(self):
        doubled = self.compare("regression", "y", ["x"])
        original = self.compare("regression", "x", ["y"])
        self.assertEqual((doubled.status_code, original.status_code), (200, 200))
        doubled_mae = next(s[1] for s in doubled.json()["scores"] if s[0] == "Ridge regression")
        original_mae = next(s[1] for s in original.json()["scores"] if s[0] == "Ridge regression")
        self.assertGreater(original_mae, 0)
        self.assertAlmostEqual(doubled_mae, 2 * original_mae, places=6)

    def test_rejects_invalid_requests(self):
        cases = [
            ("missing", ["x"], {}),
            ("label", ["label"], {}),
            ("label", ["x", "x"], {}),
            ("label", ["d"], {}),
            ("d", ["x"], {}),
            ("label", ["x"], {"page": 1}),
            ("label", ["x"], {"page": -1}),
            ("label", [], {}),
            ("label", ["x"], {"unexpected": True}),
        ]
        for target, features, extra in cases:
            with self.subTest(target=target, features=features, extra=extra):
                response = self.compare("classification", target, features, **extra)
                self.assertEqual(response.status_code, 422, response.text)

    def test_missing_dataset(self):
        response = self.client.post("/api/ml/missing/compare", json={
            "task": "classification", "target": "label", "features": ["x"]})
        self.assertEqual(response.status_code, 404, response.text)

    def test_bounded_deterministic_sample_and_nulls(self):
        path = self.home / "large.parquet"
        with store.engine() as con:
            sql = ("SELECT i AS x, i % 2 AS label, "
                   "CASE WHEN i % 20 = 0 THEN NULL "
                   "WHEN i % 20 = 1 THEN repeat('a', 96) ELSE 'ok' END AS c "
                   "FROM range(10050) t(i)")
            con.sql(sql).write_parquet(str(path))
        self.key = store.ingest("PRIVATE_DATA_FILE", path)["id"]
        path.unlink()
        seen = []
        def capture(source, target, features, task):
            seen.append(source.copy())
            return {}
        with patch("backend.ml.train", side_effect=capture):
            for _ in range(2):
                response = self.compare("classification", "label", ["x", "c"])
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["sampled_rows"], 10000)
        self.assertEqual(len(seen), 2)
        self.assertTrue(seen[0].equals(seen[1]))
        self.assertEqual(len(seen[0]), 10000)
        self.assertGreater(seen[0]["c"].isna().sum(), 400)
        self.assertGreater(seen[0]["c"].eq("ok").sum(), 0)
        self.assertGreater(seen[0]["c"].eq("a" * 96).sum(), 0)
    def test_rejects_selected_long_categories(self):
        path = self.home / "long.parquet"
        with store.engine() as con:
            con.sql("SELECT i AS x, i % 2 AS label, CASE WHEN i=0 THEN repeat('f', 97) ELSE 'ok' END AS feature, CASE WHEN i=1 THEN repeat('t', 97) ELSE 'ok' END AS target, repeat('u', 97) AS unused FROM range(120) t(i)").write_parquet(str(path))
        self.key = store.ingest("PRIVATE_DATA_FILE", path)["id"]
        path.unlink()
        with patch("backend.ml.train", return_value={}) as train:
            for target, features in (("target", ["x"]), ("label", ["feature"])):
                response = self.compare("classification", target, features)
                self.assertEqual(response.status_code, 422, response.text)
                self.assertIn("96 characters", response.json()["detail"])
            train.assert_not_called()
            response = self.compare("classification", "label", ["x"])
            self.assertEqual(response.status_code, 200, response.text)
            train.assert_called_once()