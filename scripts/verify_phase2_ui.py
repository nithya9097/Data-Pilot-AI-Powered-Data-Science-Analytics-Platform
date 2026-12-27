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

                page.goto(url + "/studio/")
                page.set_input_files("input[type=file]", "data/sample/retail_orders.csv")
                page.wait_for_selector(".bar")
                click("Clean & profile")
                page.wait_for_selector(".p2stats")
                assert "36" in page.locator(".p2stats").first.inner_text()
                if os.getenv("DP_CAPTURE"):
                    page.screenshot(path="../p2.png")
                page.get_by_text("Remove exact duplicate rows", exact=False).check()
                for name in ["Region", "Channel", "Delivery days"]:
                    page.get_by_label(name + " fill", exact=True).select_option("auto")
                click("Run Isolation Forest")
                page.get_by_text("sampled rows out of", exact=False).wait_for()
                click("Preview changes")
                page.get_by_text("Review the cleaned copy", exact=True).wait_for()
                assert "1,475" in page.locator(".p2stats").first.inner_text()
                click("Save as new version")
                page.get_by_role("button", name="Undo", exact=True).wait_for()
                page.get_by_text("Saved comparison and recipe", exact=False).wait_for()
                click("Undo")
                page.locator(".p2stats").first.get_by_text(
                    "1,487", exact=True
                ).wait_for()
                click("Redo")
                page.locator(".p2stats").first.get_by_text(
                    "1,475", exact=True
                ).wait_for()
                for name in ("CSV", "PARQUET", "Python recipe"):
                    with page.expect_download() as d:
                        click(name)
                    assert d.value.path().stat().st_size > 0
                page.set_viewport_size(dict(width=390, height=844))
                assert page.evaluate("document.documentElement.scrollWidth") <= 390
                page.reload()
                page.get_by_text("1,475", exact=True).wait_for()
                page.goto(url + "/")
                page.wait_for_selector(".line")
                assert not errors, errors
                browser.close()
                print(
                    "PASS: imports, classic app, analysis, profiling, forest, preview, save, undo, redo, three downloads, mobile layout and reload."
                )
        finally:
            server.terminate()
            server.wait()


if __name__ == "__main__":
    check()
