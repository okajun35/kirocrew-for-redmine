"""Copy the selected projects' issues into the local index (SPEC-local-index §5).

* first run and the daily check read every issue of each root
  (``project_id=<root>&subproject_id=*``) in the ``closedPolicy`` scope, and
  drop copied issues Redmine no longer returns (deleted, moved, hidden);
* other runs read only ``updated_on>=<last seen>`` with every status, then
  apply ``closedPolicy`` locally (an issue closed since stays consistent);
* comments (journals) come afterwards, one issue at a time, open issues and
  the most recently updated first, at most ``JOURNAL_WORKERS`` at once.

Only one sync runs at a time (``index.write_lock``). The backend runs it in a
thread: on demand ("sync now", settings saved) and every ``INTERVAL_SECS``.
"""

import datetime as dt
import json
import threading
from concurrent.futures import ThreadPoolExecutor

from . import index, settings
from .util import ToolError

PAGE = 100
JOURNAL_WORKERS = 2
JOURNAL_BATCH = 20
CHECK_EVERY_SECS = 24 * 3600
INTERVAL_SECS = 900
FIRST_DELAY_SECS = 60
MAX_COUNT_PROJECTS = 60
# measured on the in-house Redmine, 2026-11-25 (SPEC-local-index §2.3)
SECS_PER_PAGE = 1.3
SECS_PER_JOURNAL = 0.10

_lock = threading.Lock()
_progress = {"running": False, "phase": None, "done": 0, "total": 0,
             "startedAt": None, "finishedAt": None, "error": None}
_scheduler = None
_scheduler_lock = threading.Lock()
_cancel = threading.Event()
STOP_JOIN_MAX_SECS = 5.0


class _SyncCancelled(Exception):
    pass


def _check_cancel():
    if _cancel.is_set():
        raise _SyncCancelled()


def _get(client, path, params=None):
    _check_cancel()
    return client.get(path, params or {})


def progress():
    with _lock:
        return dict(_progress)


def _set(**kw):
    with _lock:
        _progress.update(kw)


def _bump(n):
    with _lock:
        _progress["done"] += n


def _parse_iso(s):
    try:
        return dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    except (TypeError, ValueError):
        return None


def _year_ago():
    t = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=365)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _keep(it, policy, year_ago):
    """Whether closedPolicy keeps this issue in the copy."""
    if not (it.get("status") or {}).get("is_closed"):
        return True
    if policy == "none":
        return False
    if policy == "recent_year":
        return (it.get("updated_on") or "") >= year_ago
    return True


def _pages(client, params):
    offset = 0
    while True:
        res = _get(client, "/issues.json", {**params, "offset": offset, "limit": PAGE})
        batch = res.get("issues") or []
        yield batch
        offset += len(batch)
        if not batch or offset >= int(res.get("total_count") or 0):
            return


def _passes(policy, year_ago):
    """(status_id, updated_on floor) pairs that together cover the policy."""
    if policy == "none":
        return [("open", None)]
    if policy == "recent_year":
        return [("open", None), ("closed", year_ago)]
    return [("*", None)]


def _state(conn, root):
    row = conn.execute("SELECT * FROM sync_state WHERE root_id=?", (root,)).fetchone()
    if row is None:
        conn.execute("INSERT INTO sync_state(root_id) VALUES (?)", (root,))
        row = conn.execute("SELECT * FROM sync_state WHERE root_id=?", (root,)).fetchone()
    return row


def sync_root(conn, client, root, policy, full=False, closed_ids=None):
    """Bring one root up to date. Returns the number of issues read."""
    closed_ids = index.closed_status_ids(conn) if closed_ids is None else closed_ids
    st = _state(conn, root)
    last = st["last_updated_on"]
    checked = _parse_iso(st["last_full_check"])
    check = full or not last or checked is None or \
        (dt.datetime.now(dt.timezone.utc) - checked).total_seconds() > CHECK_EVERY_SECS
    year_ago = _year_ago()
    base = {"project_id": root, "subproject_id": "*", "sort": "updated_on:asc"}
    newest = last or ""
    seen, read = set(), 0
    passes = _passes(policy, year_ago) if check else [("*", last)]
    for status, floor in passes:
        params = {**base, "status_id": status}
        if floor:
            params["updated_on"] = ">=" + floor
        for batch in _pages(client, params):
            drop = []
            for it in batch:
                read += 1
                it = index.with_is_closed(it, closed_ids)
                if not _keep(it, policy, year_ago):
                    drop.append(it["id"])
                    continue
                seen.add(it["id"])
                index.upsert_issue(conn, it, root, closed_ids)
                newest = max(newest, it.get("updated_on") or "")
            if drop:
                index.delete_issues(conn, drop)
            conn.commit()
            _bump(len(batch))
    now = index.now_iso()
    if check:
        stale = [r["id"] for r in conn.execute("SELECT id FROM issues WHERE root_id=?", (root,))
                 if r["id"] not in seen]
        index.delete_issues(conn, stale)
        conn.execute("UPDATE sync_state SET last_full_check=? WHERE root_id=?", (now, root))
    conn.execute(
        "UPDATE sync_state SET last_updated_on=?, last_synced_at=?, last_error=NULL,"
        " consecutive_failures=0 WHERE root_id=?", (newest or None, now, root))
    conn.commit()
    return read


def sync_journals(conn, client, limit=None):
    """Fetch comments for issues whose copy has none yet. Returns how many were fetched."""
    rows = conn.execute(
        "SELECT id FROM issues WHERE journals_synced_at IS NULL"
        " ORDER BY is_closed ASC, updated_on DESC" + (" LIMIT ?" if limit else ""),
        (limit,) if limit else (),
    ).fetchall()
    ids = [r["id"] for r in rows]
    _set(phase="journals", done=0, total=len(ids))

    def one(iid):
        try:
            res = _get(client, f"/issues/{iid}.json", {"include": "journals"})
            return iid, res.get("issue") or {}, None
        except ToolError as e:
            return iid, None, e.code

    fetched = 0
    with ThreadPoolExecutor(max_workers=JOURNAL_WORKERS) as pool:
        for i in range(0, len(ids), JOURNAL_BATCH):
            gone = []
            for iid, it, code in pool.map(one, ids[i:i + JOURNAL_BATCH]):
                if code == "not_found":
                    gone.append(iid)
                elif it is not None:
                    index.set_journals(conn, iid, it.get("journals") or [], index.now_iso())
                    fetched += 1
            if gone:
                index.delete_issues(conn, gone)
            conn.commit()
            _set(done=min(len(ids), i + JOURNAL_BATCH))
    return fetched


def run(client, full=False, journals=True):
    """One sync of every selected root. Returns a result dict; never raises ToolError."""
    view = settings.view()
    roots, policy = view["syncRoots"], view["closedPolicy"]
    with index.write_lock() as got:
        if not got:
            return {"ok": False, "code": "sync_busy"}
        _set(running=True, phase="issues", done=0, total=0, startedAt=index.now_iso(),
             finishedAt=None, error=None)
        conn = index.connect()
        errors = []
        try:
            if index.get_info(conn, "baseUrl") != client.base_url:
                index.clear(conn)
                index.set_info(conn, "baseUrl", client.base_url)
            marks = ",".join("?" * len(roots)) or "NULL"
            gone = [r["id"] for r in conn.execute(
                f"SELECT id FROM issues WHERE root_id NOT IN ({marks})", roots)]
            index.delete_issues(conn, gone)
            conn.execute(f"DELETE FROM sync_state WHERE root_id NOT IN ({marks})", roots)
            conn.commit()
            closed_ids = None
            try:
                res = _get(client, "/issue_statuses.json")
                closed_ids = {s.get("id") for s in res.get("issue_statuses") or [] if s.get("is_closed")}
                index.set_info(conn, "closedStatusIds", json.dumps(sorted(closed_ids)))
                conn.commit()
            except ToolError:
                pass  # fall back to the saved set; the root loop reports the failure
            for root in roots:
                try:
                    sync_root(conn, client, root, policy, full=full, closed_ids=closed_ids)
                except ToolError as e:
                    conn.rollback()
                    errors.append({"rootId": root, "code": e.code})
                    _state(conn, root)
                    conn.execute(
                        "UPDATE sync_state SET last_error=?, consecutive_failures=consecutive_failures+1"
                        " WHERE root_id=?", (e.code, root))
                    conn.commit()
            fetched = 0
            if journals and not errors:
                try:
                    fetched = sync_journals(conn, client)
                except ToolError as e:
                    errors.append({"rootId": None, "code": e.code})
            out = {"ok": not errors, "errors": errors, "journals": fetched,
                   **index.status_summary(conn)}
            return out
        except _SyncCancelled:
            conn.rollback()
            raise
        finally:
            conn.close()
            _set(running=False, phase=None, finishedAt=index.now_iso(),
                 error=errors[0]["code"] if errors else None)


def start_background(client_factory, full=False):
    """Run ``run`` in a daemon thread unless one is already running here."""
    with _lock:
        if _progress["running"]:
            return False
        _progress["running"] = True

    def work():
        try:
            run(client_factory(), full=full)
        except _SyncCancelled:
            _set(running=False, error=None, finishedAt=index.now_iso())
        except ToolError as e:
            _set(running=False, error=e.code, finishedAt=index.now_iso())
        except Exception:  # never kill the gateway thread pool; state shows the failure
            _set(running=False, error="internal", finishedAt=index.now_iso())

    threading.Thread(target=work, name="redmine-board-sync", daemon=True).start()
    return True


def start_scheduler(client_factory, interval=INTERVAL_SECS, first_delay=FIRST_DELAY_SECS):
    """Incremental sync every ``interval`` seconds while roots are selected (idempotent)."""
    global _scheduler
    with _scheduler_lock:
        if _scheduler is not None and _scheduler.is_alive():
            return False
        _cancel.clear()
        stop = threading.Event()

        def loop():
            if stop.wait(first_delay):
                return
            while not stop.is_set():
                try:
                    if settings.view()["syncRoots"]:
                        start_background(client_factory)
                except Exception:
                    pass
                if stop.wait(interval):
                    return

        thread = threading.Thread(target=loop, name="redmine-board-sync-cron", daemon=True)
        thread._redmine_board_stop = stop
        _scheduler = thread
        thread.start()
        return True


def stop_scheduler(timeout=3.0):
    """Stop the scheduler and cancel a running sync. Safe to call repeatedly."""
    global _scheduler
    with _scheduler_lock:
        thread = _scheduler
        _scheduler = None
        _cancel.set()
        if thread is not None:
            stop = getattr(thread, "_redmine_board_stop", None)
            if stop is not None:
                stop.set()
            if thread.is_alive() and thread is not threading.current_thread():
                thread.join(max(0.0, min(float(timeout), STOP_JOIN_MAX_SECS)))


def project_counts(client, project_ids):
    """{id: {all, open}} including subprojects, two ``limit=1`` requests each."""
    ids = [int(i) for i in project_ids][:MAX_COUNT_PROJECTS]

    def one(pid):
        def n(status):
            res = client.get("/issues.json", {"project_id": pid, "subproject_id": "*",
                                               "status_id": status, "limit": 1})
            return int(res.get("total_count") or 0)
        try:
            return pid, {"all": n("*"), "open": n("open")}
        except ToolError as e:
            return pid, {"error": e.code}

    if not ids:
        return {}
    with ThreadPoolExecutor(max_workers=min(4, len(ids))) as pool:
        return {str(pid): c for pid, c in pool.map(one, ids)}


def estimate(issue_count):
    """Seconds for a first sync of ``issue_count`` issues (pages + comments)."""
    pages = -(-int(issue_count) // PAGE)
    return round(pages * SECS_PER_PAGE + issue_count * SECS_PER_JOURNAL / JOURNAL_WORKERS)
