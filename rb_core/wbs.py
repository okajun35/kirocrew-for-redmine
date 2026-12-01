"""WBS 画面: 手元のコピーから親子のツリーを組み、期間と進み具合を親へ積み上げる。

検索式で選んだチケット（``matched``）に、その祖先と子孫（``matched=False``、文脈として薄く出す）
を足して木にする。最上位の木は、プロジェクト・カテゴリ・対象バージョン・担当者のどれかで束ねる。

積み上げ（子を持つ行とグループの行）:

* 期間: 子孫の開始日の最小〜期日の最大（自分の日付も含む）
* 進み具合: 葉（子の無い行）の進捗率の平均。完了の葉は 100%。
  葉のすべてに予定工数があれば工数の加重平均にする
* 件数: 葉の数と、そのうち完了の数。予定工数の合計
"""

import datetime as dt
import json

# 進み具合の 5 段階（悪いほど大きい）。親とグループには子の中で一番悪いものを付ける
HEALTH = ("done", "planned", "ontrack", "behind", "overdue")
# 「順調」とみなす、予定の進み具合からの遅れの許容（ポイント）
BEHIND_TOLERANCE = 10


def expected_ratio(start, due, today):
    """開始日〜期日のうち今日までに過ぎた割合（%）。日付が揃わなければ None。両端の日を含めて数える。"""
    if not start or not due or start > due:
        return None
    s, d, t = (dt.date.fromisoformat(v) for v in (start, due, today))
    total = (d - s).days + 1
    passed = (t - s).days + 1
    return max(0, min(100, round(passed * 100 / total)))


def health_of(closed, done_ratio, start, due, today):
    """1 件の状態: done（完了）/ planned（開始前）/ ontrack（順調）/ behind（遅れ気味）/ overdue（期日超過）。

    Redmine のガントの判定（完了 → 期日超過 → ペース）に合わせる。期日の無いチケットは遅れと判定できないので順調とする。
    """
    if closed:
        return "done"
    if start and start > today:
        return "planned"
    if due and due < today:
        return "overdue"
    exp = expected_ratio(start, due, today)
    if exp is not None and int(done_ratio or 0) < exp - BEHIND_TOLERANCE:
        return "behind"
    return "ontrack"


def _worst(healths):
    return max(healths, key=HEALTH.index) if healths else "ontrack"

from . import index, local, query as qmod, settings

GROUPS = ("none", "project", "category", "version", "assignee")
MAX_NODES = 1500
_GROUP_REF = {"project": "project", "category": "category", "version": "fixed_version", "assignee": "assigned_to"}


def _node(summary, raw, matched):
    n = dict(summary)
    n["estimatedHours"] = raw.get("estimated_hours")
    n["matched"] = matched
    n["children"] = []
    return n


def _fetch(conn, ids):
    out = []
    ids = list(ids)
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        marks = ",".join("?" * len(chunk))
        out += conn.execute(f"SELECT id, parent_id, raw FROM issues WHERE id IN ({marks})", chunk).fetchall()
    return out


def _children_of(conn, ids):
    out = []
    ids = list(ids)
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        marks = ",".join("?" * len(chunk))
        out += conn.execute(f"SELECT id, parent_id, raw FROM issues WHERE parent_id IN ({marks})", chunk).fetchall()
    return out


def _rollup(n, today):
    """``n`` の子から ``rollup`` を作る（子を持たない行は自分の値）。戻り値は葉の (進捗, 工数) の一覧。"""
    if not n["children"]:
        closed = n["status"]["isClosed"]
        pct = 100 if closed else int(n.get("doneRatio") or 0)
        est = n.get("estimatedHours")
        n["rollup"] = None
        n["expectedRatio"] = expected_ratio(n.get("startDate"), n.get("dueDate"), today)
        n["health"] = health_of(closed, n.get("doneRatio"), n.get("startDate"), n.get("dueDate"), today)
        return [(pct, est, closed, n["health"])], n.get("startDate"), n.get("dueDate")
    leaves, starts, dues = [], [n.get("startDate")], [n.get("dueDate")]
    for c in n["children"]:
        lv, s, d = _rollup(c, today)
        leaves += lv
        starts.append(s)
        dues.append(d)
    n["rollup"] = _summary(leaves, starts, dues, today)
    n["expectedRatio"] = n["rollup"]["expectedRatio"]
    n["health"] = n["rollup"]["health"]
    return leaves, n["rollup"]["start"], n["rollup"]["due"]


def _summary(leaves, starts, dues, today):
    starts = [s for s in starts if s]
    dues = [d for d in dues if d]
    ests = [lf[1] for lf in leaves]
    if leaves and all(isinstance(e, (int, float)) and e > 0 for e in ests):
        total = sum(ests)
        pct = sum(lf[0] * lf[1] for lf in leaves) / total
    else:
        pct = sum(lf[0] for lf in leaves) / len(leaves) if leaves else 0
    closed = sum(1 for lf in leaves if lf[2])
    due = max(dues) if dues else None
    start = min(starts) if starts else None
    counts = {h: 0 for h in HEALTH}
    for lf in leaves:
        counts[lf[3]] += 1
    return {
        "start": start,
        "expectedRatio": expected_ratio(start, due, today),
        "health": _worst([lf[3] for lf in leaves]),
        "healthCounts": counts,
        "due": due,
        "doneRatio": round(pct),
        "leaves": len(leaves),
        "closed": closed,
        "estimatedHours": round(sum(e for e in ests if isinstance(e, (int, float))), 1) or None,
        "overdue": bool(due and due < today and closed < len(leaves)),
    }


def _sort(nodes):
    nodes.sort(key=lambda n: (n.get("startDate") or "9999", n["id"]))
    for n in nodes:
        _sort(n["children"])


def _group_key(n, group):
    if group == "none":
        return ("", None, None)
    if group == "project":
        ref = n.get("project")
    elif group == "category":
        ref = n.get("category")
    elif group == "version":
        ref = n.get("fixedVersion")
    else:
        ref = n.get("assignedTo")
    if not ref:
        return ("~", None, None)  # 未設定は最後
    # カテゴリとバージョンはプロジェクトごとにあり、同じ名前が別のものを指すことがある
    return (ref.get("name") or "", ref.get("id"), ref.get("name"))


def _group_project(members, group):
    if group not in ("category", "version"):
        return None
    names = {(n.get("project") or {}).get("name") for n in members}
    return names.pop() if len(names) == 1 else None


def build(client, expr, group="project"):
    if group not in GROUPS:
        group = "project"
    conn = local._open(settings.view()["syncRoots"])
    try:
        parsed = qmod.parse(expr or "")
        where, args, errors, _ = local._compile(client, parsed, default_open=False)
        rows = conn.execute(f"SELECT id, parent_id, raw FROM issues WHERE {where} ORDER BY id LIMIT ?",
                            args + [MAX_NODES + 1]).fetchall()
        truncated = len(rows) > MAX_NODES
        rows = rows[:MAX_NODES]
        matched_ids = {r["id"] for r in rows}
        found = {r["id"]: (r, True) for r in rows}

        # 祖先（木の上側）
        want = {r["parent_id"] for r in rows if r["parent_id"] and r["parent_id"] not in found}
        for _ in range(20):
            if not want or len(found) >= MAX_NODES:
                break
            got = _fetch(conn, want)
            for r in got:
                found.setdefault(r["id"], (r, False))
            want = {r["parent_id"] for r in got if r["parent_id"] and r["parent_id"] not in found}
        # 子孫（選んだ親の中身）
        frontier = set(matched_ids)
        for _ in range(20):
            if not frontier or len(found) >= MAX_NODES:
                break
            got = [r for r in _children_of(conn, frontier) if r["id"] not in found]
            for r in got[:max(0, MAX_NODES - len(found))]:
                found[r["id"]] = (r, False)
            frontier = {r["id"] for r in got}

        from .issues import summary

        web = index._Web(index.get_info(conn, "baseUrl"))
        nodes = {}
        for i, (r, m) in found.items():
            raw = json.loads(r["raw"])
            nodes[i] = _node(summary(web, raw), raw, m)
        tops = []
        for i, n in nodes.items():
            pid = n.get("parentId")
            (nodes[pid]["children"] if pid in nodes else tops).append(n)
        _sort(tops)

        today = dt.date.today().isoformat()
        buckets = {}
        for n in tops:
            buckets.setdefault(_group_key(n, group), []).append(n)
        groups = []
        for (sort_name, gid, gname), members in sorted(buckets.items(), key=lambda kv: kv[0][0]):
            leaves, starts, dues = [], [], []
            for n in members:
                lv, s, d = _rollup(n, today)
                leaves += lv
                starts.append(s)
                dues.append(d)
            groups.append({
                "key": f"{group}:{gid if gid is not None else 'none'}",
                "id": gid, "name": gname, "projectName": _group_project(members, group),
                "rollup": _summary(leaves, starts, dues, today),
                "children": members,
            })
        all_starts = [g["rollup"]["start"] for g in groups if g["rollup"]["start"]]
        all_dues = [g["rollup"]["due"] for g in groups if g["rollup"]["due"]]
        return {
            "group": group, "groups": groups,
            "total": len(matched_ids), "nodes": len(nodes), "truncated": truncated,
            "range": {"start": min(all_starts + all_dues) if all_starts or all_dues else None,
                      "end": max(all_starts + all_dues) if all_starts or all_dues else None},
            "today": today,
            "chips": parsed.chips(), "errors": errors, "source": "local",
            "sync": local._sync_info(conn),
        }
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# エージェント向けの要約（MCP redmine_wbs / redmine_board_current）
# ---------------------------------------------------------------------------

RULES = {
    "done": "status is closed",
    "planned": "start date is after today",
    "overdue": "due date is before today and not closed",
    "behind": f"done ratio is {BEHIND_TOLERANCE}+ points below the expected ratio (share of days from start to due passed by today)",
    "ontrack": "none of the above (issues without a due date are counted here)",
}
MAX_ATTENTION = 40


def _leaves(nodes):
    for n in nodes:
        if n["children"]:
            yield from _leaves(n["children"])
        else:
            yield n


def summary(client, expr, group="project"):
    """WBS の状態を、エージェントが説明に使える形に縮める（木そのものは返さない）。"""
    res = build(client, expr, group)
    groups, attention = [], []
    for g in res["groups"]:
        ru = g["rollup"]
        groups.append({
            "name": g["name"] if g["name"] is not None else ("(all)" if res["group"] == "none" else "(not set)"),
            "projectName": g["projectName"], "start": ru["start"], "due": ru["due"],
            "doneRatio": ru["doneRatio"], "expectedRatio": ru["expectedRatio"], "health": ru["health"],
            "healthCounts": ru["healthCounts"], "issues": ru["leaves"], "closed": ru["closed"],
        })
        for n in _leaves(g["children"]):
            if n["health"] in ("overdue", "behind"):
                attention.append({
                    "id": n["id"], "health": n["health"], "group": g["name"],
                    "project": (n.get("project") or {}).get("name"),
                    "assignee": (n.get("assignedTo") or {}).get("name"),
                    "status": (n.get("status") or {}).get("name"),
                    "start": n.get("startDate"), "due": n.get("dueDate"),
                    "doneRatio": n.get("doneRatio"), "expectedRatio": n.get("expectedRatio"),
                    "parentId": n.get("parentId"), "matched": n.get("matched"),
                    "subject": n.get("subject") or "",
                })
    # 期日超過を先に、期日の古い順
    attention.sort(key=lambda a: (a["health"] != "overdue", a["due"] or "9999", a["id"]))
    totals = {h: sum(g["healthCounts"][h] for g in groups) for h in HEALTH}
    return {
        "query": expr, "group": res["group"], "today": res["today"], "range": res["range"],
        "issues": res["total"], "rows": res["nodes"], "truncated": res["truncated"],
        "healthTotals": totals, "healthRules": RULES, "groups": groups,
        "attention": attention[:MAX_ATTENTION], "attentionTotal": len(attention),
        "errors": res["errors"], "syncedAt": (res.get("sync") or {}).get("syncedAt"),
    }
