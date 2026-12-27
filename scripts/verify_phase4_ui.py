"""Optional browser check. Uses a temporary catalog and a separate loopback server."""

import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx


class RetryTemporaryDirectory(tempfile.TemporaryDirectory):
    def cleanup(self):
        for attempt in range(20):
            try:
                return super().cleanup()
            except PermissionError:
                if attempt == 19: raise
                time.sleep(0.25)

def check():
    from playwright.sync_api import sync_playwright
    with RetryTemporaryDirectory(dir=Path.cwd()) as folder, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        env = dict(
            os.environ,
            DATAPILOT_HOME=folder,
            DATABASE_URL="",
            REDIS_URL="",
            GROQ_API_KEY="mock-only",
            GROQ_MODEL="test-planner",
        )
        server = subprocess.Popen(
            [
                sys.executable,
                "-c",
                """import sys, uvicorn
from backend import chat
from backend.main import app
def mock_plan(payload):
    return chat.sql.Plan(op="sum",metric="sales",group="region",filters=[],order="desc",limit=2)
chat.request_plan = mock_plan
uvicorn.run(app,host="127.0.0.1",port=int(sys.argv[1]),log_level="warning")
""",
                str(port),
            ],
            env=env,
        )
        url = f"http://127.0.0.1:{port}"
        try:
            for _ in range(60):
                if server.poll() is not None:
                    raise RuntimeError("Server failed to start.")
                try:
                    httpx.get(
                        url + "/studio/", trust_env=False, timeout=2
                    ).raise_for_status()
                    break
                except (httpx.ConnectError, httpx.ConnectTimeout):
                    time.sleep(1)
            with sync_playwright() as pw:
                browser = pw.chromium.launch(
                    executable_path=os.getenv("CHROMIUM_PATH") or None
                )
                page = browser.new_page(viewport={"width": 1360, "height": 960})
                page.set_default_timeout(30000)
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))

                def click(name):
                    page.get_by_role("button", name=name, exact=True).click()

                requests = []
                page.on("request", lambda r: requests.append(r.url))
                page.goto(url + "/studio/")
                click("Create demo dataset")
                page.wait_for_selector(".bar")
                click("Open chat")
                question = page.get_by_label("Data question")

                def calls(step):
                    return sum(r.endswith("/" + step) for r in requests)

                question.fill("sum sales by region where category = Home")
                click("Preview local SQL")
                statement = page.locator("article .p4-sql")
                assert "Home" in statement.inner_text()
                assert question.is_disabled() and not calls("execute")
                click("Cancel")
                click("Preview local SQL")
                click("Approve & run locally")
                page.locator(".p4-answer").get_by_text("159750000").wait_for()
                assert calls("execute") == 1 and not calls("generate")
                question.fill("Top two regions by sales?")
                click("Review Groq request")
                disclosure = page.locator("article")
                assert "Top two regions" in disclosure.inner_text()
                assert "159750000" not in disclosure.inner_text()
                assert "mock-only" not in disclosure.inner_text()
                assert not calls("generate")
                click("Cancel")
                click("Review Groq request")
                click("Send once to Groq")
                assert "LIMIT 2" in statement.inner_text()
                assert calls("generate") == 1 and calls("execute") == 1
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate("document.documentElement.scrollWidth") <= 390
                click("Approve & run locally")
                page.get_by_text("2 groups returned", exact=False).wait_for()
                assert calls("execute") == 2
                click("Edit last question")
                assert question.input_value() == "Top two regions by sales?"
                click("Clear history")
                assert not page.locator(".p4-answer").count()
                question.fill("count rows")
                click("Preview local SQL")
                statement.wait_for()
                page.set_input_files(
                    "input[type=file]",
                    {
                        "name": "another.csv",
                        "mimeType": "text/csv",
                        "buffer": b"City,Units\nPune,3\n",
                    },
                )
                page.locator(".p4 h2").get_by_text("another.csv").wait_for()
                assert not statement.count() and not question.input_value()
                assert calls("execute") == 2 and calls("generate") == 1
                assert all(r.startswith(url + "/") for r in requests)
                assert not errors, errors
                browser.close()
                print(
                    "PASS - local query, mocked AI, consent, approval, cancellation, desktop and mobile, history and dataset switch."
                )
        finally:
            if os.name == "nt" and server.poll() is None:
                subprocess.run([str(Path(os.environ["SystemRoot"]) / "System32" / "taskkill.exe"), "/PID", str(server.pid), "/T", "/F"], check=True, stdout=subprocess.DEVNULL)
            else:
                server.terminate()
            server.wait()


if __name__ == "__main__":
    check()
