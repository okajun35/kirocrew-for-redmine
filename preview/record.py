#!/usr/bin/env python3
"""Record the preview server's GET responses as fixtures for the static demo.

The input is a running preview/server.py. The output is plain JSON keyed by
canonical method + path + sorted query, exactly the keys the shim in fixtures
mode produces. No credentials are requested or written.
"""

import argparse
import datetime as dt
import json
from pathlib import Path
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = "/api/apps/redmine-board"
EXPRESSIONS = ["assignee:me", "author:me -assignee:me", "due:overdue", ""]
DATE_FILTER_EXPRESSIONS = [
    "assignee:me updated:today",
    "assignee:me updated:<7d",
    "assignee:me updated:<30d",
]
WBS_GROUPS = ["project", "category", "version", "assignee", "none"]
MAX_DETAIL_IDS = 15


def canonical(method, path):
    parts = urllib.parse.urlsplit(path)
    # current=1 は「画面に出している」印で、応答は変わらない。鍵から外す
    pairs = [kv for kv in urllib.parse.parse_qsl(parts.query, keep_blank_values=True) if kv[0] != "current"]
    pairs.sort()
    q = urllib.parse.urlencode(pairs)
    return f"{method} {parts.path}" + (f"?{q}" if q else "")


def qs(params):
    clean = {k: v for k, v in params.items() if v is not None and v != ""}
    return "?" + urllib.parse.urlencode(clean) if clean else ""


def get_json(server, path, timeout=30):
    url = server.rstrip("/") + API + path
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def record(server, path, responses, timeout=30):
    obj = get_json(server, path, timeout)
    responses[canonical("GET", API + path)] = obj
    return obj


def wait_for_sync(server, seconds):
    deadline = time.time() + seconds
    last = None
    while time.time() < deadline:
        try:
            st = get_json(server, "/sync/status")
            last = st
            if not st.get("progress", {}).get("running") and (st.get("issues") or not st.get("syncRoots")):
                return st
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError):
            pass
        time.sleep(1)
    raise SystemExit(f"sync did not finish within {seconds}s: {last!r}")


def main():
    ap = argparse.ArgumentParser(description="record Redmine Board preview fixtures")
    ap.add_argument("--server", default="http://127.0.0.1:8765")
    ap.add_argument("--out", default="preview/fixtures.json")
    ap.add_argument("--wait", type=int, default=180, help="seconds to wait for the initial sync")
    args = ap.parse_args()

    responses = {}
    st = wait_for_sync(args.server, args.wait)

    # Startup and settings screens.
    meta = record(args.server, "/meta", responses)
    record(args.server, "/settings", responses)
    record(args.server, "/members", responses)
    record(args.server, "/views", responses)
    record(args.server, "/show", responses)
    record(args.server, "/sync/status", responses)

    projects = meta.get("projects") or []
    project_ids = [str(p["id"]) for p in projects if isinstance(p.get("id"), int)]
    if project_ids:
        record(args.server, "/sync/counts" + qs({"ids": ",".join(sorted(project_ids, key=int))}), responses)

    options_by_project = {}
    for p in projects:
        ident = p.get("identifier")
        if ident:
            options_by_project[ident] = record(args.server, "/options" + qs({"project": ident}), responses)

    # The four list tabs and the principal operations on them. Query keys are
    # canonicalized, so parameter order here does not have to mirror the UI.
    issue_ids = []
    for expr in EXPRESSIONS:
        record(args.server, "/issues" + qs({"query": expr, "limit": 1}), responses)
        # relevance is only a valid backend request when the expression has a
        # search term; the empty tab omits the query key and uses updated_on.
        sorts = ("updated_on:desc", "relevance:desc") if expr else ("updated_on:desc",)
        for sort in sorts:
            res = record(args.server, "/issues" + qs({
                "query": expr, "sort": sort, "offset": 0, "limit": 50,
            }), responses)
            if sort == "updated_on:desc":
                for it in res.get("issues") or []:
                    if it.get("id") not in issue_ids:
                        issue_ids.append(it["id"])
        for axis in ("stage", "assignee"):
            res = record(args.server, "/board" + qs({
                "query": expr, "perColumn": 30, "sort": "updated_on:desc", "axis": axis,
            }), responses)
            if expr == EXPRESSIONS[0] and axis == "stage":
                for col in res.get("columns") or []:
                    for it in col.get("issues") or []:
                        if it.get("id") not in issue_ids:
                            issue_ids.append(it["id"])
        for group in WBS_GROUPS:
            record(args.server, "/wbs" + qs({"query": expr, "group": group}), responses)

    for expr in DATE_FILTER_EXPRESSIONS:
        record(args.server, "/issues" + qs({
            "query": expr, "sort": "updated_on:desc", "offset": 0, "limit": 50,
        }), responses)
        record(args.server, "/board" + qs({
            "query": expr, "perColumn": 30, "sort": "updated_on:desc", "axis": "stage",
        }), responses)
        record(args.server, "/wbs" + qs({"query": expr, "group": "project"}), responses)

    # Details and similar issues for cards visible in the recorded first page.
    for iid in issue_ids[:MAX_DETAIL_IDS]:
        record(args.server, "/issue" + qs({"id": iid}), responses)
        record(args.server, "/similar" + qs({"id": iid, "limit": 5}), responses)

    # Milestone bars used when a project/version is selected.
    seen_versions = set()
    for opts in options_by_project.values():
        for v in opts.get("versions") or []:
            vid = v.get("id")
            if isinstance(vid, int) and vid not in seen_versions:
                seen_versions.add(vid)
                record(args.server, "/version" + qs({"id": vid}), responses)

    out = {
        "version": 1,
        "recordedAt": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "source": "preview/server.py",
        "responses": dict(sorted(responses.items())),
    }
    path = Path(args.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    path.write_text(text + "\n", encoding="utf-8")
    print(f"recorded {len(responses)} responses ({len(text) / 1024:.1f} KiB) -> {path}")


if __name__ == "__main__":
    main()
