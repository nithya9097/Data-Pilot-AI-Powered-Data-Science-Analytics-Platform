"""Generate synthetic orders, clean them and check big exports on a disposable catalog."""

import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient


def benchmark():
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as d:
        os.environ.update(
            DATAPILOT_HOME=d, DATABASE_URL="", REDIS_URL="", OPENAI_API_KEY=""
        )
        from backend import phase2, store
        from backend.main import app

        with TestClient(app, headers={"X-DataPilot": "local"}) as client:
            n = int(os.getenv("DP_BENCH_ROWS", "1000000"))
            path = Path(d) / "input.parquet"
            with store.engine() as db:
                db.sql(f"""SELECT i AS order_id, CASE WHEN i%20=0 THEN NULL ELSE i%5000 END AS sales,
                CASE i%3 WHEN 0 THEN ' West ' WHEN 1 THEN 'South' ELSE 'East' END AS region
                FROM range({n}) AS s(i)""").write_parquet(str(path))
            item = store.ingest("test", path)
            key = item["id"]
            start = time.monotonic()
            resp = client.post(
                f"/api/clean/{key}/preview",
                json={
                    "rules": [
                        {"column": "sales", "fill": "auto"},
                        {"column": "region", "trim": True},
                    ],
                    "dedup": True,
                },
            )
            assert resp.status_code == 200, resp.text[:300]
            token = resp.json()["token"]
            saved = client.post(f"/api/clean/{key}/save", json={"token": token}).json()
            assert saved["nrows"] == n and resp.json()["after"]["missing"] == 0
            print(
                "Preview and save:",
                n,
                "rows in",
                round(time.monotonic() - start, 2),
                "seconds",
                flush=True,
            )
            for kind in ("csv", "parquet"):
                ticket = phase2.ticket(saved["id"], kind)["url"].split("/")[-1]
                response = phase2.download(ticket)
                print(kind, Path(response.path).stat().st_size, "bytes", flush=True)
                with store.engine() as db:
                    rel = (db.read_csv if kind == "csv" else db.read_parquet)(
                        str(response.path)
                    )
                    assert rel.count("*").fetchall()[0][0] == n
            print("Both exports verified")


if __name__ == "__main__":
    benchmark()
