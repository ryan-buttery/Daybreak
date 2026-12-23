"""Non-destructive smoke test. Starts an isolated server with a fresh SQLite DB."""

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright


def check(page, url):
    page.set_default_timeout(4000)
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.on(
        "console", lambda msg: errors.append(msg.text) if msg.type == "error" else None
    )
    page.on("dialog", lambda msg: msg.accept())
    el = page.locator
    page.goto(url)
    expect(el(".card")).to_have_count(3)
    expect(el("#level")).to_have_text("37%")
    el("#play").click()
    expect(el("#play")).to_have_attribute("aria-label", "Pause preview")
    el("#scrub").press("End")
    expect(el("#level")).to_have_text("80%")
    el("#add").click()
    el("#name").fill("Browser test")
    el("#duration").fill("13")
    el("#repeat").select_option("once")
    el("#date").fill("2099-12-15")
    el("#kind").select_option("Custom")
    el("#insert").click()
    expect(el(".points button")).to_have_count(5)
    el("#at").fill("12")
    el("#levelInput").press("Home")
    el("#apply").click()
    el("#routine [type=submit]").click()
    expect(el(".card")).to_have_count(4)
    page.reload()
    el(".choose").last.click()
    expect(el("#name")).to_have_value("Browser test")
    expect(el("#duration")).to_have_value("13")
    expect(el("#date")).to_have_value("2099-12-15")
    el("#transition").click()
    expect(el(".points button")).to_have_count(5)
    el("#discard").click()
    el("#duplicate").click()
    el("#routine [type=submit]").click()
    expect(el(".card")).to_have_count(5)
    el("[role=switch]").last.click()
    expect(el("[role=switch]").last).to_have_attribute("aria-checked", "true")
    el("#more").click()
    el("#skip").click()
    expect(el(".card").last).to_contain_text("Skipping next")
    el("#more").click()
    el("#remove").click()
    expect(el(".card")).to_have_count(4)
    el("#pauseAll").click()
    el("#p60").click()
    el("#resume").click()
    expect(el("#resume")).to_have_count(0)
    el("#settings").click()
    el("#zone").select_option("Europe/London")
    el("#saveZone").click()
    expect(el("dialog")).not_to_be_visible()
    el('a[href="#devices"]').click()
    el("#test1").click()
    expect(el("dialog")).to_contain_text("Brightness")
    el("#close").click()
    el("#control1").click()
    el("#off").click()
    el("#test1").click()
    expect(el("dialog")).to_contain_text("Off")
    el("#close").click()
    el("#pair").click()
    expect(el("#address")).to_be_visible()
    el("#close").click()
    el('a[href="#history"]').click()
    expect(el("#refresh")).to_be_visible()
    el('nav a[href="#routines"]').click()
    expect(el("#list")).to_be_visible()
    for width in [1280, 1024, 840, 768, 412, 375, 320]:
        page.set_viewport_size({"width": width, "height": 800})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (
            width
        )
        el(".choose").first.click()
        expect(el("#name")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (
            width
        )
        el("#name").fill("Edited routine")
        el("#routine [type=submit]").click()
        expect(el(".card").first).to_contain_text("Edited routine")
        expect(el("#toast")).to_have_text("Routine saved")
        if width <= 800:
            expect(el("#editor")).not_to_be_visible()
    assert not errors, errors


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as data,
        socket.socket() as sock,
        sync_playwright() as pw,
    ):
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        url = f"http://127.0.0.1:{port}"
        server = subprocess.Popen(
            [
                os.getenv("SERVER_PYTHON", sys.executable),
                "-m",
                "uvicorn",
                "daybreak.app:app",
                "--port",
                str(port),
                "--log-level",
                "warning",
            ],
            env={
                **os.environ,
                "DAYBREAK_DATA": data,
                "DAYBREAK_PASSWORD": "",
                "SYSLOG_HOST": "",
            },
        )
        try:
            for _ in range(50):
                try:
                    urlopen(url + "/health", timeout=1).close()
                    break
                except OSError:
                    time.sleep(0.1)
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
            check(browser.new_page(), url)
            print("Browser checks passed")
            browser.close()
        finally:
            server.terminate()
            server.wait()
