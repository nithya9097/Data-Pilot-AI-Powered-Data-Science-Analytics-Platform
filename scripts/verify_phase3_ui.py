"""Optional browser check. Uses a temporary catalog and a separate loopback server."""

import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright


def check():
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        env = dict(
            os.environ,
            DATAPILOT_HOME=folder,
            DATABASE_URL="",
            REDIS_URL="",
            OPENAI_API_KEY="",
        )
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "backend.main:app",
                "--port",
                str(port),
                "--log-level",
                "warning",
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
                except httpx.ConnectError:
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
                click("EDA & charts")
                page.wait_for_selector(".edaStats")
                assert "10,000" in page.locator(".scope").inner_text()
                page.wait_for_selector('svg[aria-label^="Histogram"]')
                if os.getenv("DP_CAPTURE"):
                    page.screenshot(path="../eda-desktop.png")
                page.get_by_label("Chart selection").select_option("1")
                page.wait_for_selector(".eda-bars")
                page.get_by_label("Chart selection").select_option("3")
                page.wait_for_selector('svg[aria-label^="Row counts"]')
                page.locator(".matrix button").first.click()
                page.wait_for_selector('svg[aria-label^="Scatter"]')
                assert page.locator(".edaGrid circle").count() == 400
                with page.expect_download() as down:
                    click("Save page JSON")
                assert down.value.path().stat().st_size > 0
                assert not any(
                    "/suggest" in r or not r.startswith(url + "/") for r in requests
                )
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate("document.documentElement.scrollWidth") <= 390
                page.set_input_files(
                    "input[type=file]",
                    {
                        "name": "cities.csv",
                        "mimeType": "text/csv",
                        "buffer": b"City,Type\nHyderabad,Store\nPune,App\nPune,Store\n",
                    },
                )
                page.locator(".eda-bars").get_by_text("Pune").wait_for()
                assert not page.locator(".matrix button").count()
                click("Clean & profile")
                page.wait_for_selector(".p2stats")
                click("Explore")
                page.wait_for_selector(".bar")
                page.goto(url + "/")
                page.wait_for_selector(".line")
                assert not errors, errors
                browser.close()
                print(
                    "PASS: demo, four chart types, heatmap, 400 dots, JSON, text-only, desktop, mobile, V1/V2 navigation and no automatic external requests."
                )
        finally:
            server.terminate()
            server.wait()


if __name__ == "__main__":
    check()
