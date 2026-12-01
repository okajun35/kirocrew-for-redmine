#!/usr/bin/env python3
"""Serve the Redmine Board preview without Kiro Crew.

Standard library only. The real ``backend.routes:register_routes`` table is
invoked behind a tiny aiohttp/Request compatibility layer, so the preview uses
the same handlers as the installed app. Runtime data goes to preview/.data.
"""

import argparse
import asyncio
import importlib
import json
import logging
import mimetypes
import os
from pathlib import Path
import sys
import threading
import traceback
import types
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parent.parent
PREVIEW = ROOT / "preview"
DIST = PREVIEW / "dist"
DATA_DIR = PREVIEW / ".data"
API_PREFIX = "/api/apps/redmine-board"
SYNTH_ROOT = "_redmine_board_preview_app"
MAX_BODY_BYTES = 256 * 1024


def install_aiohttp_stub():
    """backend.handlers imports ``from aiohttp import web`` but only needs
    ``web.json_response`` here. Provide that one seam with stdlib types."""
    if "aiohttp" in sys.modules:
        return
    aiohttp = types.ModuleType("aiohttp")
    web = types.ModuleType("aiohttp.web")

    class Response:
        def __init__(self, text="", status=200, content_type="text/plain"):
            self.text = text
            self.body = text.encode("utf-8")
            self.status = status
            self.content_type = content_type
            self.charset = "utf-8"
            self.headers = {"Content-Type": f"{content_type}; charset=utf-8"}

    def json_response(obj, status=200, dumps=None):
        dump = dumps or (lambda o: json.dumps(o, ensure_ascii=False))
        return Response(dump(obj), status=status, content_type="application/json")

    web.Response = Response
    web.json_response = json_response
    aiohttp.web = web
    sys.modules["aiohttp"] = aiohttp
    sys.modules["aiohttp.web"] = web


def load_backend():
    """Import backend/routes.py as the gateway does: as a package below a
    synthetic root, so its relative imports (``..rb_core``) work unchanged."""
    os.environ["REDMINE_BOARD_DATA_DIR"] = str(DATA_DIR)
    install_aiohttp_stub()
    if SYNTH_ROOT not in sys.modules:
        root = types.ModuleType(SYNTH_ROOT)
        root.__path__ = [str(ROOT)]
        sys.modules[SYNTH_ROOT] = root
    return types.SimpleNamespace(
        routes=importlib.import_module(f"{SYNTH_ROOT}.backend.routes"),
        settings=importlib.import_module(f"{SYNTH_ROOT}.rb_core.settings"),
        sync=importlib.import_module(f"{SYNTH_ROOT}.rb_core.sync"),
        client=importlib.import_module(f"{SYNTH_ROOT}.rb_core.client"),
    )


class PreviewCtx:
    sdk_level = 1
    data_dir = DATA_DIR

    def __init__(self):
        self.logger = logging.getLogger("redmine-board-preview")

    async def require_owner(self, _request, _op):
        # The preview is a local, single-user harness. In the real gateway this
        # is the owner gate; here it always allows the operation.
        return None


class StubRequest(dict):
    """The pieces of aiohttp.web.Request the app's handlers use."""

    def __init__(self, method, query_string, body):
        super().__init__(user="preview-owner", app="")
        self.method = method
        self.query = dict(urllib.parse.parse_qsl(query_string, keep_blank_values=True))
        self.content_length = len(body)
        self._body = body

    async def json(self):
        text = self._body.decode("utf-8")
        return json.loads(text)


def key_from_env(data):
    users = data.get("users") or {}
    # dev_tanaka is the seeded user who owns enough assignments for the first
    # "assignee:me" screen to be meaningful. Fall back for other env files.
    preferred = users.get("dev_tanaka") or {}
    if preferred.get("api_key"):
        return preferred["api_key"]
    for row in users.values():
        if isinstance(row, dict) and row.get("api_key"):
            return row["api_key"]
    return data.get("admin_key")


def apply_env(mods, env_path):
    with open(env_path, encoding="utf-8") as f:
        data = json.load(f)
    base = data.get("base")
    key = key_from_env(data)
    if not base or not key:
        raise SystemExit("env JSON must contain base and users.<name>.api_key (or admin_key)")
    mods.settings.save(base_url=base, api_key=key)
    roots = []
    for p in data.get("projects") or []:
        if isinstance(p, dict) and isinstance(p.get("id"), int):
            roots.append(p["id"])
    if roots:
        mods.settings.save(sync_roots=roots, closed_policy="all")
    print(f"loaded env: {base} ({len(roots)} sync root(s))")
    return roots


class PreviewHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        if self.server.verbose:
            super().log_message(fmt, *args)

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def do_PUT(self):
        self.dispatch("PUT")

    def do_PATCH(self):
        self.dispatch("PATCH")

    def do_DELETE(self):
        self.dispatch("DELETE")

    def dispatch(self, method):
        parsed = urllib.parse.urlsplit(self.path)
        if parsed.path == API_PREFIX or parsed.path.startswith(API_PREFIX + "/"):
            self.handle_api(method, parsed)
            return
        if method != "GET":
            self.send_json({"error": "not found", "code": "not_found"}, 404)
            return
        self.serve_static(parsed.path)

    def read_body(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        # Handlers enforce the same 256 KiB cap using content_length. Do not
        # buffer arbitrarily large requests in the preview server itself.
        body = self.rfile.read(min(length, MAX_BODY_BYTES + 1)) if length else b""
        if length > MAX_BODY_BYTES:
            self.close_connection = True
        return body[:MAX_BODY_BYTES + 1]

    def route_for(self, method, path):
        sub = path[len(API_PREFIX):] or "/"
        if not sub.startswith("/"):
            return None
        for route in self.server.routes:
            if route.method == method and route.path == sub:
                return route
        return None

    def handle_api(self, method, parsed):
        route = self.route_for(method, parsed.path)
        if route is None:
            self.send_json({"error": "not found", "code": "not_found"}, 404)
            return
        body = self.read_body()
        request = StubRequest(method, parsed.query, body)

        async def invoke():
            return await route.handler(request, self.server.ctx)

        try:
            response = asyncio.run(invoke())
            payload = response.body if isinstance(response.body, bytes) else bytes(response.body)
            self.send_response(response.status)
            for name, value in getattr(response, "headers", {}).items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(payload)
        except Exception as e:  # keep the preview server alive; backend has its own error mapping
            self.server.ctx.logger.error("preview route failed: %s", type(e).__name__)
            if self.server.verbose:
                traceback.print_exc()
            self.send_json({"error": "internal error", "code": "internal"}, 500)
        finally:
            self.close_connection = True

    def send_json(self, obj, status=200):
        payload = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(payload)
        self.close_connection = True

    def serve_static(self, raw_path):
        path = urllib.parse.unquote(urllib.parse.urlsplit(raw_path).path)
        if path in ("", "/"):
            target = DIST / "index.html"
        else:
            rel = path.lstrip("/")
            target = (DIST / rel).resolve()
            try:
                target.relative_to(DIST.resolve())
            except ValueError:
                self.send_error(403)
                return
            if not target.is_file() or not path.startswith("/assets/"):
                target = DIST / "index.html"
        if not target.is_file():
            payload = ("preview/dist is missing. Build it first with:\n"
                       "  ui/node_modules/.bin/vite build --config preview/vite.config.ts\n").encode("utf-8")
            self.send_response(503)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            self.close_connection = True
            return
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if target.suffix in (".js", ".mjs"):
            ctype = "text/javascript"
        elif target.suffix == ".html":
            ctype = "text/html"
        payload = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text/") or ctype == "text/javascript" else ""))
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store" if target.name == "index.html" else "public, max-age=3600")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(payload)
        self.close_connection = True


def allow_sandbox_proxy_for_localhost():
    """Inside some sandboxed shells, localhost is in NO_PROXY but the host's
    published Docker ports are reachable through the sandbox's configured
    proxy. Outside that sandbox this function changes nothing."""
    if not os.environ.get("SANDBOX_RUNTIME"):
        return
    for name in ("NO_PROXY", "no_proxy"):
        raw = os.environ.get(name)
        if not raw:
            continue
        kept = [x for x in raw.split(",") if x.strip() not in ("localhost", "127.0.0.1", "::1")]
        os.environ[name] = ",".join(kept)


def main():
    ap = argparse.ArgumentParser(description="Redmine Board preview server (no Kiro Crew)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--env", help="env JSON with base and users.<name>.api_key; the file is only read, never copied")
    ap.add_argument("--no-sync", action="store_true", help="do not start the initial sync after loading --env")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    allow_sandbox_proxy_for_localhost()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(DATA_DIR, 0o700)
    except OSError:
        pass

    mods = load_backend()
    roots = apply_env(mods, args.env) if args.env else []
    ctx = PreviewCtx()
    routes = mods.routes.register_routes(ctx)

    if roots and not args.no_sync:
        started = mods.sync.start_background(mods.client.from_settings, full=True)
        if started:
            print("initial sync started in the background")

    server = ThreadingHTTPServer((args.host, args.port), PreviewHandler)
    server.ctx = ctx
    server.routes = routes
    server.verbose = args.verbose
    host, port = server.server_address[:2]
    print(f"Redmine Board preview: http://{host}:{port}/")
    print(f"data directory: {DATA_DIR}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
