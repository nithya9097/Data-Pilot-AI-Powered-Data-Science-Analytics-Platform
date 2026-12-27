"""Synthetic files only. No request in this suite needs a provider or real secret."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
import sqlalchemy as sa
from fastapi.testclient import TestClient

from backend import chat, chat_sql as sql, store
from backend.main import app

BASE = dict(
    op="sum", metric="Sales", group="Region", filters=[], order="desc", limit=20
)


class ChatTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="phase 4 ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        db = sa.create_engine("sqlite:///" + (self.home / "catalog.db").as_posix())
        self.addCleanup(db.dispose)
        self.enterContext(
            patch.multiple(store, HOME=self.home, db=db, check_space=lambda: None)
        )
        self.enterContext(patch.object(chat, "_pending", {}))
        self.enterContext(
            patch.dict(
                os.environ,
                GROQ_API_KEY="fake-private-key",
                GROQ_MODEL="fake-model",
                REDIS_URL="",
            )
        )
        self.c = self.enterContext(TestClient(app, headers={"X-DataPilot": "local"}))
        self.client = self.enterContext(patch("backend.chat.httpx.Client"))
        self.post = self.client.return_value.__enter__.return_value.post
        self.key = self.save(
            """select * from (values ('PRIVATE_SOUTH',110),('PRIVATE_SOUTH',20),('North',70),(NULL,NULL)) t(Region,Sales)"""
        )
        self.other = self.save(
            "select 'OTHER_SECRET' Region, 99999 Sales, 1 OtherColumn"
        )

    def save(self, query):
        path = self.home / "source.parquet"
        with store.engine() as con:
            con.sql(query).write_parquet(str(path))
        key = store.ingest("private-name.parquet", path)["id"]
        path.unlink()
        return key

    def call(self, action, data, expected=200, key=None):
        r = self.c.post("/api/chat/" + (key or self.key) + "/" + action, json=data)
        self.assertEqual(r.status_code, expected, r.text[:200])
        self.assertEqual(r.headers["cache-control"], "no-store")
        return r.json()

    def answer(self, plan):
        text = plan if isinstance(plan, str) else json.dumps(plan)
        self.post.return_value.json.return_value = {
            "status": "completed",
            "output": [
                {"type": "message", "content": [{"type": "output_text", "text": text}]}
            ],
        }

    def ask(self, plan, expected=200):
        self.answer(plan)
        token = self.call("disclose", {"text": "total Sales by Region"})["token"]
        return self.call("generate", dict(token=token, consent=True), expected)

    def local(self, text="sum Sales by Region", key=None):
        return self.call("local", dict(text=text), key=key)

    def execute(self, review, expected=200, key=None):
        return self.call(
            "execute", dict(token=review["token"], approved=True), expected, key
        )

    def test_local_full_aggregate_and_scope(self):
        with patch.dict(os.environ, GROQ_API_KEY=""):
            self.call("disclose", dict(text="count rows"), 409)
            r = self.local("What are total sales by region?")
            self.assertEqual(r["params"], [])
            self.assertIn("FROM dataset AS d", r["sql"])
            self.assertNotIn(self.key, r["sql"])
            self.assertEqual(
                self.execute(r)["rows"],
                [["PRIVATE_SOUTH", 130], ["North", 70], [None, None]],
            )
            self.assertEqual(
                self.execute(self.local("count rows where Region = North"))["rows"],
                [[1]],
            )
            self.assertEqual(self.execute(self.local("distinct Region"))["rows"], [[2]])
            self.assertEqual(
                self.execute(self.local("sum Sales", self.other), key=self.other)[
                    "rows"
                ],
                [[99999]],
            )
            self.post.assert_not_called()

    def test_disclosure_and_approval_are_distinct_single_use_steps(self):
        question = "Which region leads in sales?"
        self.answer(BASE)
        with patch.object(chat, "execute_worker") as worker:
            d = self.call("disclose", dict(text=question))
            t = d["token"]
            self.call("generate", dict(token=t), 422)
            self.call("generate", dict(token=t, consent=1), 422)
            self.call("generate", dict(token=t, consent=False), 403)
            self.call("generate", dict(token=t, consent=True, text="changed"), 422)
            self.call("generate", dict(token=t, consent=True), 409, self.other)
            self.execute(d, 409)
            self.post.assert_not_called()
            approved = self.call("generate", dict(token=t, consent=True))
            self.assertNotIn("rows", approved)
            self.call("generate", dict(token=t, consent=True), 409)
            self.call("generate", dict(token=approved["token"], consent=True), 409)
            worker.assert_not_called()
        self.post.assert_called_once()
        self.assertEqual(self.post.call_args.args, (chat.ENDPOINT,))
        self.assertFalse(self.client.call_args.kwargs["follow_redirects"])
        self.assertFalse(self.client.call_args.kwargs["trust_env"])
        payload = self.post.call_args.kwargs["json"]
        self.assertEqual(d["payload"], payload)
        self.assertNotIn("store", payload)
        self.assertEqual(
            json.loads(payload["input"]),
            {
                "question": question,
                "fields": [
                    {"name": "Region", "type": "VARCHAR"},
                    {"name": "Sales", "type": "INTEGER"},
                ],
            },
        )
        self.assertEqual(self.execute(approved)["rows"][0], ["PRIVATE_SOUTH", 130])
        self.execute(approved, 409)
        follow = self.call("disclose", dict(text="count rows"))
        self.post.assert_called_once()
        self.assertNotIn(question, str(follow))
        for secret in [
            "fake-private-key",
            "PRIVATE_SOUTH",
            "North",
            "OTHER_SECRET",
            "private-name",
            "OtherColumn",
            self.key,
            str(self.home),
            t,
        ]:
            self.assertNotIn(secret, str(payload))
            self.assertNotIn(secret, str(follow))

    def test_approval_tampering_missing_consent_cross_version_and_cancel(self):
        review = self.local()
        t = review["token"]
        with patch.object(chat, "execute_worker") as worker:
            self.call("execute", dict(token=t), 422)
            self.call("execute", dict(token=t, approved=False), 403)
            self.call("execute", dict(token=t, approved="true"), 422)
            for field in ["sql", "params", "path", "plan", "limit", "key"]:
                self.call(
                    "execute", dict(token=t, approved=True, **{field: "altered"}), 422
                )
            self.execute(review, 409, self.other)
            self.call("cancel", dict(token=t))
            self.execute(review, 409)
            self.execute({"token": "f" * 64}, 409)
            worker.assert_not_called()

    def test_expiry_deleted_and_changed_snapshot(self):
        with patch.object(chat, "TTL", -1):
            self.execute(self.local(), 409)
            d = self.call("disclose", dict(text="count rows"))
            self.call("generate", dict(token=d["token"], consent=True), 409)
        r = self.local()
        f = store.file_for(self.key)
        ns = f.stat().st_mtime_ns + 10**10
        os.utime(f, ns=(ns, ns))
        self.execute(r, 409)
        r = self.local()
        self.assertEqual(self.c.delete("/api/datasets/" + self.key).status_code, 200)
        self.execute(r, 404)
        self.call("local", dict(text="count rows"), 404, "invalid")
        self.post.assert_not_called()

    def test_bounded_pending_queue(self):
        first = self.local()
        for _ in range(65):
            self.local("count rows")
        self.assertEqual(len(chat._pending), 64)
        self.execute(first, 409)

    def test_strict_plan_no_raw_sql_or_unapproved_sources(self):
        attacks = [
            "SELECT 1; DELETE FROM dataset",
            "DROP TABLE dataset",
            "SELECT * FROM read_csv('example.csv')",
            "SELECT * FROM read_parquet('https://example.invalid/test')",
            "SELECT * FROM information_schema.tables",
            "SELECT * FROM other_dataset",
            "ATTACH 'other.db'",
            "COPY dataset TO 'output.csv'",
            "INSTALL httpfs",
            "SELECT * FROM dataset JOIN other USING (id)",
            "SELECT * FROM dataset UNION SELECT 1",
            "PRAGMA version",
            "UPDATE dataset SET Sales = 0",
            "SELECT * FROM range(1000000)",
        ]
        before = store.file_for(self.key).read_bytes()
        with patch.object(chat, "execute_worker") as worker:
            for attack in attacks:
                with self.subTest(attack=attack):
                    self.ask(attack, 502)
                    self.ask(dict(BASE, metric=attack), 422)
                    self.call("local", dict(text=attack), 422)
            for overrides in [
                dict(sql="SELECT 1"),
                dict(table="other"),
                dict(limit=True),
                dict(limit=101),
                dict(limit=0),
                dict(limit="1"),
                dict(order="asc;"),
                dict(op="delete"),
                dict(filters=[dict(field="Sales", op="gt", value="0")] * 4),
                dict(filters=[dict(field="Sales", op="raw", value="0")]),
            ]:
                self.ask(dict(BASE, **overrides), 502)
            for overrides in [
                dict(group="OtherColumn"),
                dict(metric="Region"),
                dict(op="unsupported"),
                dict(filters=[dict(field="x", op="eq", value="")]),
            ]:
                self.ask(dict(BASE, **overrides), 422)
            self.ask(
                '{"op":"count","op":"sum","metric":"Sales","group":"","limit":1,"order":"asc","filters":[]}',
                502,
            )
            worker.assert_not_called()
        self.assertEqual(store.file_for(self.key).read_bytes(), before)

    def test_bound_literals_and_quoted_columns(self):
        literal = "North' OR 1=1; --"
        r = self.ask(dict(BASE, filters=[dict(field="Region", op="eq", value=literal)]))
        self.assertEqual(r["params"], [literal])
        self.assertNotIn(literal, r["sql"])
        self.assertIn('d."Region" = ?', r["sql"])
        self.assertEqual(self.execute(r)["rows"], [])
        key = self.save('select 3 as "a"";--"')
        r = self.local('sum a";--', key)
        self.assertEqual(self.execute(r, key=key)["rows"], [[3]])

    def test_limits_and_order(self):
        key = self.save(
            "select i Sales, repeat('a',270)||i Region from range(150) t(i)"
        )
        self.key = key
        r = self.ask(dict(BASE, limit=100, order="asc"))
        result = self.execute(r)
        self.assertTrue(result["clipped"])
        self.assertEqual(len(result["rows"]), 100)
        self.assertEqual(len(result["rows"][0][0]), 256)
        self.assertEqual([row[1] for row in result["rows"]], list(range(100)))
        r = self.ask(
            dict(
                BASE,
                filters=[
                    dict(field="Sales", op="ge", value="145"),
                    dict(field="Sales", op="lt", value="148"),
                ],
                limit=2,
            )
        )
        self.assertEqual([x[1] for x in self.execute(r)["rows"]], [147, 146])
        self.key = self.save(
            "select i Sales, repeat('字',270)||i Region from range(100) t(i)"
        )
        self.execute(self.ask(dict(BASE, limit=100)), 422)

    def test_null_and_nonnumeric(self):
        r = self.ask(
            dict(BASE, group="", filters=[dict(field="Region", op="is_null", value="")])
        )
        self.assertEqual(self.execute(r)["rows"], [[None]])
        self.call("local", dict(text="sum Region"), 422)
        self.assertEqual(
            self.execute(self.local("count rows where Region = missing"))["rows"], [[0]]
        )

    def test_redacted_errors_and_provider_failure_consumes_ticket(self):
        self.post.side_effect = httpx.ReadTimeout("fake-private-key PRIVATE_SOUTH")
        d = self.call("disclose", dict(text="count rows"))
        req = dict(token=d["token"], consent=True)
        error = self.call("generate", req, 502)
        self.assertNotIn("fake-private-key", str(error))
        self.assertNotIn("PRIVATE_SOUTH", str(error))
        self.call("generate", req, 409)
        self.post.assert_called_once()

    def test_timeout_terminates_worker_releases_gate_and_consumes_review(self):
        r = self.local()
        with patch.object(sql, "SECONDS", 0.001):
            self.execute(r, 408)
        self.execute(r, 409)
        self.assertFalse(store.gate.locked())
        self.assertEqual(self.execute(self.local("count rows"))["rows"], [[4]])

    def test_no_worker_secrets_and_busy_workspace(self):
        r = self.local()
        with store.gate:
            self.execute(r, 409)
        with patch.object(chat.subprocess, "run") as run:
            run.return_value.stdout = b'{"rows":[],"clipped":false}'
            self.execute(r)
            kwargs = run.call_args.kwargs
            self.assertTrue({"GROQ_API_KEY", "OPENAI_API_KEY"}.isdisjoint(kwargs["env"]))
            self.assertNotIn("DATABASE_URL", kwargs["env"])
            self.assertEqual(kwargs["timeout"], 8)
            job = json.loads(kwargs["input"])
            self.assertEqual(job["query"], dict(sql=r["sql"], params=r["params"]))
            job["query"]["sql"] = "SELECT 1"
            with self.assertRaises(ValueError):
                sql.run(job)

    def test_parser_and_local_header(self):
        with sql.connection() as con:
            for query in [
                "",
                "SELECT 1; SELECT 2",
                "DELETE FROM dataset",
                "COPY dataset TO 'file.csv'",
            ]:
                with self.assertRaises(ValueError):
                    sql.check_select(con, query)
        r = self.c.post(
            "/api/chat/" + self.key + "/local",
            headers={"X-DataPilot": "bad"},
            json=dict(text="count rows"),
        )
        self.assertEqual(r.status_code, 403)
        self.post.assert_not_called()

    def test_engine_allows_only_one_saved_path(self):
        selected = store.file_for(self.key)
        with sql.connection() as con:
            sql.restrict(con, selected)
            settings = con.execute("""SELECT current_setting('allowed_paths'),
                current_setting('enable_external_access'), current_setting('lock_configuration'),
                current_setting('autoinstall_known_extensions'), current_setting('autoload_known_extensions'),
                current_setting('python_enable_replacements'),current_setting('temp_directory'),
                current_setting('threads')""").fetchall()[0]
            self.assertEqual(
                ([Path(p) for p in settings[0]], *settings[1:]), ([selected], False, True, False, False, False, "", 1)
            )
            self.assertEqual(len(con.read_parquet(str(selected)).fetchall()), 4)
            with self.assertRaises(sql.duckdb.PermissionException):
                con.read_parquet(str(store.file_for(self.other))).fetchall()

    def test_modified_schema_and_embedded_type_values_are_private(self):
        source = chat.snapshot(self.key)
        source["fields"][0]["type"] = "ENUM('secret-value')"
        with patch.object(chat, "snapshot", return_value=source):
            d = self.call("disclose", dict(text="count rows"))
        self.assertNotIn("secret-value", str(d))
        self.call("generate", dict(token=d["token"], consent=True), 409)
        self.post.assert_not_called()

    def test_refusal_partial_and_multiple_messages_are_rejected(self):
        for response in [
            {"status": "incomplete", "output": []},
            {
                "status": "completed",
                "output": [{"type": "message", "content": [{"type": "refusal"}]}],
            },
            {"status": "completed", "output": [{"type": "message", "content": []}] * 2},
        ]:
            self.post.return_value.json.return_value = response
            d = self.call("disclose", dict(text="count rows"))
            self.call("generate", dict(token=d["token"], consent=True), 502)
    def test_groq_failed_generation_string_limit(self):
        candidate = dict(BASE, limit="20")
        body = {"error": {"code": "json_validate_failed", "failed_generation": json.dumps(candidate)}}
        self.post.return_value = httpx.Response(400, json=body, request=httpx.Request("POST", "https://example.test"))
        d = self.call("disclose", dict(text="total Sales by Region"))
        r = self.call("generate", dict(token=d["token"], consent=True))
        self.assertEqual(self.execute(r)["rows"], [["PRIVATE_SOUTH", 130], ["North", 70], [None, None]])
    def test_groq_rejected_generations_remain_rejected(self):
        for code, candidate in [("json_validate_failed", dict(BASE, limit="0")), ("json_validate_failed", dict(BASE, limit="20", extra="x")), ("other", dict(BASE, limit="20"))]:
            body = {"error": {"code": code, "failed_generation": json.dumps(candidate)}}
            self.post.return_value = httpx.Response(400, json=body, request=httpx.Request("POST", "https://example.test"))
            d = self.call("disclose", dict(text="total Sales by Region"))
            self.call("generate", dict(token=d["token"], consent=True), 502)
