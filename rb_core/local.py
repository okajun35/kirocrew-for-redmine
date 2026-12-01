"""Search, list and board over the local index (SPEC-local-index §3/§7).

Same inputs and result shapes as ``issues.search_expr`` / ``issues.board_expr``,
plus ``sync`` (when the copy was last brought up to date). Redmine is asked
only for metadata (cached 10 min) to turn names into ids.
"""

from . import index, issues, query as qmod, settings
from .util import ToolError


def _sync_info(conn):
    st = index.status_summary(conn)
    return {"syncedAt": st["syncedAt"], "issues": st["issues"],
            "journalsPending": st.get("journalsPending", 0),
            "failures": max([r["consecutiveFailures"] or 0 for r in st["roots"]] or [0]),
            "lastError": next((r["lastError"] for r in st["roots"] if r["lastError"]), None)}


def _open(roots):
    index.require_ready(roots)
    conn = index.connect(readonly=True)
    if conn is None:
        raise ToolError("the first sync has not finished yet", code="sync_pending")
    return conn


def _compile(client, parsed, skip_status=False, default_open=True):
    meta = issues.build_meta(client, parsed)
    me = None
    if any(f.field in ("assignee", "author") and any(v.lower() in qmod.ME for v in f.values)
           for f in parsed.filters):
        me = issues._current_user_id(client)
    return index.compile_where(parsed, meta, me_id=me, skip_status=skip_status, default_open=default_open)


def search(client, expr, sort="updated_on:desc", offset=0, limit=25, history=False):
    roots = settings.view()["syncRoots"]
    expr = (expr or "").strip()
    did = issues.direct_id(expr)
    if did is not None:
        # "#123" opens that issue even when it is outside the synced projects
        rest_sort = "updated_on:desc" if index.is_relevance(sort) else sort
        return issues.search_expr(client, expr, sort=rest_sort, offset=offset, limit=limit)
    conn = _open(roots)
    try:
        parsed = qmod.parse(expr)
        where, args, errors, _ = _compile(client, parsed)
        rank = index.rank_match(parsed)
        rows, total = index.select(conn, where, args, sort, offset, limit, rank=rank)
        if history:
            done = settings.view().get("completedStatusIds") or []
            hist = index.history(conn, [r["id"] for r in rows], done)
            missing = [r for r in rows if hist.get(r["id"]) is None]
            for r in rows:
                if hist.get(r["id"]) is not None:
                    r["history"] = hist[r["id"]]
            if missing:
                issues.add_history(client, missing)
        return {"issues": rows, "total": total, "offset": offset, "limit": limit,
                "chips": parsed.chips(), "errors": errors, "source": "local",
                # 関連度順を頼まれたが 3 文字以上のキーワードが無く、更新日順で返したとき False
                "ranked": bool(rank) if index.is_relevance(sort) else None,
                "sync": _sync_info(conn)}
    finally:
        conn.close()


def similar(client, issue_id, limit=5):
    """似たチケット（SPEC-local-index L3）。件名と説明は手元のコピーから、無ければ Redmine から読む。"""
    roots = settings.view()["syncRoots"]
    conn = _open(roots)
    try:
        row = conn.execute("SELECT subject, description FROM issues WHERE id=?", (int(issue_id),)).fetchone()
        if row is not None:
            subject, description = row["subject"], row["description"]
        else:
            d = issues.get_issue(client, int(issue_id))
            subject, description = d.get("subject"), d.get("description")
        return {"id": int(issue_id), "issues": index.similar(conn, issue_id, subject, description, limit),
                "source": "local", "sync": _sync_info(conn)}
    finally:
        conn.close()


def board(client, expr, per_column=25, status_id=None, sort="updated_on:desc", axis="status"):
    if axis not in issues.BOARD_AXES:
        raise ToolError(f"axis must be one of {', '.join(issues.BOARD_AXES)}", code="bad_request")
    roots = settings.view()["syncRoots"]
    conn = _open(roots)
    try:
        parsed = qmod.parse(expr or "")
        if axis == "assignee":
            return _by_assignee(client, conn, parsed, per_column, sort)
        where, args, errors, _ = _compile(client, parsed, skip_status=True)
        rank = index.rank_match(parsed)
        statuses = issues.list_statuses(client)
        if axis == "stage":
            allowed = {s["id"] for s in issues._status_columns(parsed, statuses, [])}
            stage_map = settings.view().get("kanbanStages") or {}
            columns = [{"key": st["key"], "statusIds": [i for i in st["statusIds"] if i in allowed]}
                       for st in issues.stage_columns(statuses, stage_map)]
        else:
            chosen = settings.view().get("kanbanStatusIds") or []
            columns = [{"key": f"status:{s['id']}", "status": s, "statusIds": [s["id"]]}
                       for s in issues._status_columns(parsed, statuses, chosen)]
            if status_id is not None:
                columns = [c for c in columns if c["status"]["id"] == int(status_id)]
        cols = []
        for col in columns:
            if not col["statusIds"]:
                cols.append({**col, "issues": [], "total": 0})
                continue
            cw, ca = index._in("status_id", col["statusIds"])
            rows, total = index.select(conn, f"{where} AND {cw}", args + ca, sort, 0, per_column, rank=rank)
            cols.append({**col, "issues": rows, "total": total})
        return {"axis": axis, "columns": cols, "perColumn": per_column,
                "chips": parsed.chips(), "errors": errors, "source": "local",
                "sync": _sync_info(conn)}
    finally:
        conn.close()


def _by_assignee(client, conn, parsed, per_column, sort):
    where, args, errors, _ = _compile(client, parsed)
    rank = index.rank_match(parsed)
    groups = conn.execute(
        f"SELECT assigned_to_id AS aid, MAX(assigned_to_name) AS name, COUNT(*) AS n"
        f" FROM issues WHERE {where} GROUP BY assigned_to_id", args).fetchall()
    me = issues._current_user_id(client)

    def order(g):
        return (g["aid"] is None, g["aid"] != me, -g["n"], g["name"] or "")

    cols, total = [], 0
    for g in sorted(groups, key=order):
        cw, ca = ("assigned_to_id IS NULL", []) if g["aid"] is None else ("assigned_to_id = ?", [g["aid"]])
        rows, n = index.select(conn, f"{where} AND {cw}", args + ca, sort, 0, per_column, rank=rank)
        total += n
        cols.append({"key": "none" if g["aid"] is None else f"user:{g['aid']}", "name": g["name"],
                     "assigneeId": g["aid"], "issues": rows, "total": n})
    return {"axis": "assignee", "columns": cols, "perColumn": per_column,
            "truncated": False, "totalIssues": total,
            "chips": parsed.chips(), "errors": errors, "source": "local",
            "sync": _sync_info(conn)}



def status_counts(client, expr):
    """検索式に合うチケットのステータスごとの件数（多い順）。"""
    conn = _open(settings.view()["syncRoots"])
    try:
        parsed = qmod.parse(expr or "")
        where, args, _errors, _ = _compile(client, parsed)
        rows = conn.execute(
            f"SELECT status_name AS name, is_closed, COUNT(*) AS n FROM issues WHERE {where}"
            f" GROUP BY status_id ORDER BY n DESC", args).fetchall()
        return [{"status": r["name"], "closed": bool(r["is_closed"]), "issues": r["n"]} for r in rows]
    finally:
        conn.close()
