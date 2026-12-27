import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

with tempfile.TemporaryDirectory(dir=Path.cwd()) as d:
    os.environ["DATAPILOT_HOME"] = d
    os.environ.update(DATABASE_URL="", REDIS_URL="", OPENAI_API_KEY="")
    p = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.main:app",
            "--port",
            "8773",
            "--log-level",
            "warning",
        ]
    )
    try:
        for _ in range(60):
            if p.poll() is not None:
                raise RuntimeError("Benchmark server failed to start. Check port 8773.")
            try:
                httpx.get(
                    "http://127.0.0.1:8773/api/status",
                    headers={"X-DataPilot": "local"},
                    trust_env=False,
                    timeout=2,
                ).raise_for_status()
                break
            except httpx.HTTPError:
                time.sleep(1)
        else:
            raise RuntimeError("Benchmark startup timed out.")
        line = b"A,100,2025-01-01,high,7654321,test order\nB,200,2025-02-02,low,1234567,test order\n"
        chunk = line * 10000
        loops = (1024**3 - 100) // len(chunk)

        def body():
            yield b"region,sales,day,priority,code,notes\n"
            for _ in range(loops):
                yield chunk

        with httpx.Client(
            base_url="http://127.0.0.1:8773/api/",
            headers={"X-DataPilot": "local"},
            timeout=240,
            trust_env=False,
        ) as c:
            t = time.time()
            r = c.post("upload?name=volume.csv", content=body())
            print(
                r.status_code,
                r.text[:350],
                len(chunk) * loops,
                "bytes",
                time.time() - t,
                "seconds",
                flush=True,
            )
            assert r.json()["nrows"] == loops * 20000
            s = c.post(
                "summary/" + r.json()["id"],
                json=dict(op="sum", metric="sales", group="region"),
            ).json()
            print(s, flush=True)
            assert s["total"] == loops * 3000000
    finally:
        p.terminate()
        p.wait()
