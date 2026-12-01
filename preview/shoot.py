#!/usr/bin/env python3
"""Take Redmine Board preview screenshots with Playwright.

If --url is not already serving the preview, the script starts
preview/server.py as its own child process (important in sandboxed network
namespaces, and convenient otherwise). Screenshots are 1280x800.
"""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
SERVER_PY = ROOT / "preview" / "server.py"
API = "/api/apps/redmine-board"


def get_json(url, timeout=2):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def preview_ok(base):
    try:
        row = get_json(base.rstrip("/") + API + "/health", 1)
        return row.get("name") == "redmine-board"
    except Exception:
        return False


def start_server(port, env):
    cmd = [sys.executable, str(SERVER_PY), "--port", str(port)]
    if env:
        cmd += ["--env", env]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    base = f"http://127.0.0.1:{port}"
    deadline = time.time() + 10
    while time.time() < deadline:
        if proc.poll() is not None:
            out = proc.communicate()[0]
            raise SystemExit("preview server failed to start:\n" + out[-4000:])
        if preview_ok(base):
            return proc, base
        time.sleep(0.2)
    proc.terminate()
    raise SystemExit("preview server did not become ready")


def wait_sync(base, seconds):
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            st = get_json(base.rstrip("/") + API + "/sync/status", 3)
        except Exception:
            time.sleep(1)
            continue
        if not st.get("progress", {}).get("running"):
            return st
        time.sleep(1)
    raise SystemExit(f"sync did not finish within {seconds}s")


def first_view_tabs(page):
    return page.locator('div[role="tablist"]').first.locator('[role="tab"]')


def wait_board(page):
    page.wait_for_selector(".rb-page-header", timeout=20000)
    try:
        page.wait_for_selector("article", timeout=12000)
    except Exception:
        # Empty results are still a valid screen, but give the board a moment.
        page.wait_for_timeout(1500)
    page.wait_for_timeout(700)


def shoot_language(browser, base, lang, outdir):
    page = browser.new_page(viewport={"width": 1280, "height": 800}, locale="ja-JP" if lang == "ja" else "en-US")
    page.goto(base.rstrip("/") + f"/?lang={lang}", wait_until="domcontentloaded")
    wait_board(page)
    page.screenshot(path=str(outdir / f"kanban-{lang}.png"))

    tabs = first_view_tabs(page)
    tabs.nth(1).click()
    page.wait_for_selector("table tbody tr", timeout=15000)
    page.wait_for_timeout(500)
    page.screenshot(path=str(outdir / f"list-{lang}.png"))

    page.locator('span[role="group"] select').nth(1).click()
    page.wait_for_timeout(500)
    page.screenshot(path=str(outdir / f"list-date-filter-{lang}.png"))
    page.keyboard.press("Escape")

    page.locator('div[role="tablist"]').nth(1).locator('[role="tab"]').nth(3).click()
    page.wait_for_timeout(500)
    tabs = first_view_tabs(page)
    tabs.nth(2).click()
    page.wait_for_selector('div[role="list"] [role="listitem"]', timeout=15000)
    page.wait_for_timeout(2000)
    page.screenshot(path=str(outdir / f"wbs-{lang}.png"))
    page.screenshot(path=str(outdir / f"wbs-legend-{lang}.png"))

    tabs = first_view_tabs(page)
    tabs.nth(0).click()
    wait_board(page)
    page.locator("article").first.click()
    page.wait_for_selector("aside", timeout=15000)
    page.wait_for_timeout(1000)
    page.screenshot(path=str(outdir / f"issue-detail-{lang}.png"))

    page.locator(".rb-page-header button").nth(1).click()
    page.wait_for_selector("#rb-url", timeout=10000)
    page.wait_for_timeout(700)
    page.screenshot(path=str(outdir / f"settings-{lang}.png"))
    page.close()


def chromium_executable():
    """Use the Chromium already in ~/.cache/ms-playwright when the Python
    Playwright package expects a slightly different revision."""
    import os
    override = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
    if override and Path(override).is_file():
        return override
    cache = Path.home() / ".cache" / "ms-playwright"
    patterns = [
        "chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell",
        "chromium-*/chrome-linux64/chrome",
    ]
    found = []
    for pat in patterns:
        found += list(cache.glob(pat))
    if not found:
        return None
    def revision(p):
        for part in p.parts:
            if part.startswith(("chromium_headless_shell-", "chromium-")):
                try:
                    return int(part.rsplit("-", 1)[1])
                except ValueError:
                    return 0
        return 0
    return str(sorted(found, key=revision)[-1])


def main():
    ap = argparse.ArgumentParser(description="take Redmine Board preview screenshots")
    ap.add_argument("--url", help="already-running preview URL (default: start a temporary server)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--env", help="env JSON for the temporary server")
    ap.add_argument("--out", default="docs/screenshots")
    ap.add_argument("--wait", type=int, default=180, help="seconds to wait for sync")
    ap.add_argument("--lang", choices=["both", "ja", "en"], default="both")
    args = ap.parse_args()

    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    proc = None
    base = args.url.rstrip("/") if args.url else f"http://127.0.0.1:{args.port}"
    try:
        if not preview_ok(base):
            if args.url:
                raise SystemExit(f"preview is not answering at {base}")
            proc, base = start_server(args.port, args.env)
        st = wait_sync(base, args.wait)
        print(f"preview ready: {base} ({st.get('issues', 0)} synced issues)")

        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise SystemExit("Python Playwright is not installed")
        langs = ["ja", "en"] if args.lang == "both" else [args.lang]
        with sync_playwright() as p:
            executable = chromium_executable()
            browser = p.chromium.launch(headless=True, executable_path=executable) if executable else p.chromium.launch(headless=True)
            try:
                for lang in langs:
                    shoot_language(browser, base, lang, outdir)
                    print(f"screenshots for {lang} -> {outdir}")
            finally:
                browser.close()
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    main()
