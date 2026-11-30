"""Local SQLite copy of the synced projects' issues (SPEC-local-index §6/§7).

Searching, listing, the board and the tab counts read from here; writes,
the detail panel and metadata stay on REST. Only the sync (``rb_core.sync``)
and the post-write refresh write to the file, one at a time under
``index.lock``; readers open their own connection (WAL), the MCP server
read-only.

The search expression is the same ``query.parse`` output the REST path
uses. ``compile_where`` turns it into one SQL WHERE clause, so several
keywords, negations and date fields no longer need extra requests.
"""

import calendar
import contextlib
import datetime as dt
import fcntl
import json
import os
import sqlite3

from . import query as qmod
from .util import ToolError, data_dir

SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS info (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS issues (
  id INTEGER PRIMARY KEY,
  root_id INTEGER NOT NULL,
  project_id INTEGER, project_name TEXT,
  tracker_id INTEGER, tracker_name TEXT,
  status_id INTEGER, status_name TEXT, is_closed INTEGER NOT NULL DEFAULT 0,
  priority_id INTEGER, priority_name TEXT,
  assigned_to_id INTEGER, assigned_to_name TEXT,
  author_id INTEGER, author_name TEXT,
  fixed_version_id INTEGER, fixed_version_name TEXT,
  category_id INTEGER, category_name TEXT,
  parent_id INTEGER,
  subject TEXT, description TEXT,
  start_date TEXT, due_date TEXT, done_ratio INTEGER,
  created_on TEXT, updated_on TEXT, closed_on TEXT,
  custom_fields TEXT,
  raw TEXT NOT NULL,
  journals_synced_at TEXT
);
CREATE INDEX IF NOT EXISTS issues_root ON issues(root_id);
CREATE INDEX IF NOT EXISTS issues_updated ON issues(updated_on);
CREATE INDEX IF NOT EXISTS issues_status ON issues(status_id);
CREATE TABLE IF NOT EXISTS journals (
  issue_id INTEGER NOT NULL, id INTEGER NOT NULL,
  user_id INTEGER, user_name TEXT, created_on TEXT,
  notes TEXT, private_notes INTEGER NOT NULL DEFAULT 0, details TEXT,
  PRIMARY KEY (issue_id, id)
);
CREATE VIRTUAL TABLE IF NOT EXISTS issues_fts USING fts5(
  subject, description, notes, tokenize='trigram'
);
CREATE TABLE IF NOT EXISTS sync_state (
  root_id INTEGER PRIMARY KEY,
  last_updated_on TEXT,
  last_synced_at TEXT,
  last_full_check TEXT,
  last_error TEXT,
  consecutive_failures INTEGER NOT NULL DEFAULT 0
);
"""


def db_path():
    return data_dir() / "index.sqlite3"


def lock_path():
    return data_dir() / "index.lock"


def connect(readonly=False):
    """A connection to the index, or None when read-only and it is not usable yet."""
    path = db_path()
    if readonly:
        if not path.exists():
            return None
        conn = None
        try:
            conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
            names = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE name IN"
                    " ('info', 'issues', 'journals', 'issues_fts', 'sync_state')"
                ).fetchall()
            }
            if len(names) < 5:
                conn.close()
                return None
        except sqlite3.OperationalError:
            if conn is not None:
                conn.close()
            return None
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        fresh = not path.exists()
        if fresh:
            os.close(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600))
        conn = sqlite3.connect(path, timeout=10)
        os.chmod(path, 0o600)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(_SCHEMA)
        conn.execute("INSERT OR IGNORE INTO info(key, value) VALUES ('schema', ?)", (str(SCHEMA_VERSION),))
        conn.commit()
    conn.row_factory = sqlite3.Row
    return conn


@contextlib.contextmanager
def write_lock(blocking=False):
    """Yield True when this process holds the single-writer lock, else False."""
    p = lock_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(p, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


# ---------------------------------------------------------------------------
# writing
# ---------------------------------------------------------------------------

def _rid(obj):
    return obj.get("id") if isinstance(obj, dict) else None


def _rname(obj):
    return obj.get("name") if isinstance(obj, dict) else None


def _notes_text(conn, issue_id):
    rows = conn.execute(
        "SELECT notes FROM journals WHERE issue_id=? AND notes<>'' ORDER BY id", (issue_id,)
    ).fetchall()
    return "\n".join(r["notes"] for r in rows)


def _refresh_fts(conn, issue_id, subject, description):
    conn.execute("DELETE FROM issues_fts WHERE rowid=?", (issue_id,))
    conn.execute(
        "INSERT INTO issues_fts(rowid, subject, description, notes) VALUES (?,?,?,?)",
        (issue_id, subject or "", description or "", _notes_text(conn, issue_id)),
    )


def closed_status_ids(conn):
    """Closed status ids saved by the last sync (servers before 5.1 omit is_closed on issues)."""
    try:
        return set(json.loads(get_info(conn, "closedStatusIds") or "null") or [])
    except ValueError:
        return set()


def with_is_closed(it, closed_ids):
    """A copy of the issue whose status carries ``is_closed`` (from ``closed_ids`` when missing)."""
    status = it.get("status")
    if not isinstance(status, dict) or "is_closed" in status:
        return it
    return {**it, "status": {**status, "is_closed": status.get("id") in closed_ids}}


def upsert_issue(conn, it, root_id, closed_ids=None):
    """Insert or replace one issue from an ``issues.json`` row (journals stripped)."""
    from .issues import _custom_fields

    it = with_is_closed(it, closed_status_ids(conn) if closed_ids is None else closed_ids)
    iid = int(it["id"])
    raw = {k: v for k, v in it.items() if k not in ("journals", "allowed_statuses", "attachments",
                                                    "relations", "children", "changesets", "watchers")}
    status = it.get("status") or {}
    prev = conn.execute("SELECT updated_on, journals_synced_at FROM issues WHERE id=?", (iid,)).fetchone()
    # journals stay valid only while the issue did not change
    journals_at = prev["journals_synced_at"] if prev and prev["updated_on"] == it.get("updated_on") else None
    conn.execute(
        """INSERT OR REPLACE INTO issues (
             id, root_id, project_id, project_name, tracker_id, tracker_name,
             status_id, status_name, is_closed, priority_id, priority_name,
             assigned_to_id, assigned_to_name, author_id, author_name,
             fixed_version_id, fixed_version_name, category_id, category_name,
             parent_id, subject, description, start_date, due_date, done_ratio,
             created_on, updated_on, closed_on, custom_fields, raw, journals_synced_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            iid, int(root_id),
            _rid(it.get("project")), _rname(it.get("project")),
            _rid(it.get("tracker")), _rname(it.get("tracker")),
            status.get("id"), status.get("name"), 1 if status.get("is_closed") else 0,
            _rid(it.get("priority")), _rname(it.get("priority")),
            _rid(it.get("assigned_to")), _rname(it.get("assigned_to")),
            _rid(it.get("author")), _rname(it.get("author")),
            _rid(it.get("fixed_version")), _rname(it.get("fixed_version")),
            _rid(it.get("category")), _rname(it.get("category")),
            _rid(it.get("parent")),
            it.get("subject") or "", it.get("description") or "",
            it.get("start_date"), it.get("due_date"), it.get("done_ratio"),
            it.get("created_on"), it.get("updated_on"), it.get("closed_on"),
            json.dumps(_custom_fields(it), ensure_ascii=False),
            json.dumps(raw, ensure_ascii=False),
            journals_at,
        ),
    )
    _refresh_fts(conn, iid, it.get("subject"), it.get("description"))


def set_journals(conn, issue_id, journals, synced_at):
    issue_id = int(issue_id)
    conn.execute("DELETE FROM journals WHERE issue_id=?", (issue_id,))
    conn.executemany(
        "INSERT INTO journals (issue_id, id, user_id, user_name, created_on, notes, private_notes, details)"
        " VALUES (?,?,?,?,?,?,?,?)",
        [
            (issue_id, j.get("id"), _rid(j.get("user")), _rname(j.get("user")), j.get("created_on"),
             j.get("notes") or "", 1 if j.get("private_notes") else 0,
             json.dumps(j.get("details") or [], ensure_ascii=False))
            for j in journals or [] if j.get("id") is not None
        ],
    )
    row = conn.execute("SELECT subject, description FROM issues WHERE id=?", (issue_id,)).fetchone()
    if row is not None:
        conn.execute("UPDATE issues SET journals_synced_at=? WHERE id=?", (synced_at, issue_id))
        _refresh_fts(conn, issue_id, row["subject"], row["description"])


def delete_issues(conn, ids):
    ids = [int(i) for i in ids]
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        marks = ",".join("?" * len(chunk))
        conn.execute(f"DELETE FROM issues WHERE id IN ({marks})", chunk)
        conn.execute(f"DELETE FROM journals WHERE issue_id IN ({marks})", chunk)
        conn.execute(f"DELETE FROM issues_fts WHERE rowid IN ({marks})", chunk)


def clear(conn):
    conn.execute("DELETE FROM issues")
    conn.execute("DELETE FROM journals")
    conn.execute("DELETE FROM issues_fts")
    conn.execute("DELETE FROM sync_state")


def get_info(conn, key):
    row = conn.execute("SELECT value FROM info WHERE key=?", (key,)).fetchone()
    return row["value"] if row else None


def set_info(conn, key, value):
    conn.execute("INSERT OR REPLACE INTO info(key, value) VALUES (?,?)", (key, value))


def reset():
    """Drop every copied issue (the server or the key changed)."""
    if not db_path().exists():
        return
    with write_lock(blocking=True):
        conn = connect()
        try:
            clear(conn)
            set_info(conn, "baseUrl", "")
            conn.commit()
        finally:
            conn.close()


def refresh_from_detail(raw_issue):
    """Best-effort: update one already-copied issue after a detail read or a write.

    Skipped when the sync holds the lock or the issue is not in the copy; the
    next incremental sync picks it up then.
    """
    if not raw_issue or raw_issue.get("id") is None or not db_path().exists():
        return False
    with write_lock() as got:
        if not got:
            return False
        conn = connect()
        try:
            row = conn.execute("SELECT root_id FROM issues WHERE id=?", (int(raw_issue["id"]),)).fetchone()
            if row is None:
                return False
            upsert_issue(conn, raw_issue, row["root_id"])
            if isinstance(raw_issue.get("journals"), list):
                set_journals(conn, raw_issue["id"], raw_issue["journals"], now_iso())
            conn.commit()
            return True
        finally:
            conn.close()


def now_iso():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# expression -> SQL (SPEC-local-index §7)
# ---------------------------------------------------------------------------

_LIST_COLS = {
    "tracker": "tracker_id", "priority": "priority_id", "assignee": "assigned_to_id",
    "author": "author_id", "version": "fixed_version_id", "category": "category_id",
    "parent": "parent_id",
}
_DATE_COLS = {
    "created": ("created_on", True), "updated": ("updated_on", True), "closed": ("closed_on", True),
    "due": ("due_date", False), "start": ("start_date", False),
}


def _week_start(day):
    return day - dt.timedelta(days=day.weekday())  # Monday (SPEC-local-index §7)


def _month_range(year, month):
    last = calendar.monthrange(year, month)[1]
    return dt.date(year, month, 1), dt.date(year, month, last)


def date_bounds(code, today):
    """(op, a, b) for a ``query._date_value`` code; op is 'between', '>=', '<=', '<', '>'."""
    d = dt.timedelta
    if code == "t":
        return "between", today, today
    if code == "ld":
        return "between", today - d(1), today - d(1)
    if code == "w":
        s = _week_start(today)
        return "between", s, s + d(6)
    if code == "lw":
        s = _week_start(today) - d(7)
        return "between", s, s + d(6)
    if code == "m":
        return ("between",) + _month_range(today.year, today.month)
    if code == "lm":
        first = today.replace(day=1) - d(1)
        return ("between",) + _month_range(first.year, first.month)
    if code == "y":
        return "between", dt.date(today.year, 1, 1), dt.date(today.year, 12, 31)
    if code == "<t+0":  # overdue
        return "<", today, None
    if code.startswith(">t-"):  # less than N days ago
        return "between", today - d(int(code[3:])), today
    if code.startswith("<t-"):  # more than N days ago
        return "<=", today - d(int(code[3:])), None
    if code.startswith("><"):
        a, b = code[2:].split("|")
        return "between", dt.date.fromisoformat(a), dt.date.fromisoformat(b)
    for op in (">=", "<=", ">", "<", "="):
        if code.startswith(op):
            day = dt.date.fromisoformat(code[len(op):])
            return ("between", day, day) if op == "=" else (op, day, None)
    raise ValueError(code)


def _date_sql(col, is_datetime, code, today):
    op, a, b = date_bounds(code, today)
    expr = f"date({col}, 'localtime')" if is_datetime else col
    if op == "between":
        return f"({col} IS NOT NULL AND {expr} BETWEEN ? AND ?)", [a.isoformat(), b.isoformat()]
    return f"({col} IS NOT NULL AND {expr} {op} ?)", [a.isoformat()]


def _in(col, values, negate=False):
    marks = ",".join("?" * len(values))
    if negate:
        return f"({col} IS NULL OR {col} NOT IN ({marks}))", list(values)
    return f"{col} IN ({marks})", list(values)


def _descendants(projects, pid):
    kids = {}
    for p in projects:
        kids.setdefault(p.get("parentId"), []).append(p["id"])
    out, stack = [], [pid]
    while stack:
        cur = stack.pop()
        out.append(cur)
        stack += kids.get(cur, [])
    return out


def _fts_phrase(text):
    return '"' + text.replace('"', '""') + '"'


def term_sql(term):
    """One keyword: FTS5 trigram MATCH for 3+ characters, LIKE below that."""
    text = term.text
    if len(text) >= 3:
        sub, args = "SELECT rowid FROM issues_fts WHERE issues_fts MATCH ?", [_fts_phrase(text)]
    else:
        like = "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        sub = ("SELECT rowid FROM issues_fts WHERE subject LIKE ? ESCAPE '\\'"
               " OR description LIKE ? ESCAPE '\\' OR notes LIKE ? ESCAPE '\\'")
        args = [like, like, like]
    return f"id {'NOT IN' if term.negated else 'IN'} ({sub})", args


def compile_where(parsed, meta, me_id=None, today=None, skip_status=False, default_open=True):
    """Return (where_sql, args, errors, has_status) for a parsed expression.

    ``skip_status`` leaves the status filter out (the board puts the status
    into its columns instead). ``default_open=False`` keeps closed issues
    when the expression names no status (the WBS shows the whole plan).
    """
    today = today or dt.date.today()
    errors = list(parsed.errors)
    clauses, args = [], []

    def add(sql, a):
        clauses.append(sql)
        args.extend(a)

    has_status = False
    project_scope = None
    sub_filter = None
    for f in parsed.filters:
        if f.field.startswith("cf."):
            name = f.field[len("cf."):]
            hits = meta._find(meta.custom_fields, name)
            if len(hits) != 1:
                errors.append({"token": f.raw, "code": "unknown_value", "value": name})
                continue
            cf_id = hits[0]["id"]
            exists = ("EXISTS (SELECT 1 FROM json_each(issues.custom_fields) j"
                      " WHERE json_extract(j.value,'$.id')=? AND {cond})")
            val = "json_extract(j.value,'$.value')"
            if f.op == "*":
                add(exists.format(cond=f"{val}<>''"), [cf_id])
            elif f.op == "!*":
                add("NOT " + exists.format(cond=f"{val}<>''"), [cf_id])
            elif f.values:
                vals = [qmod._resolve_scalar(v) for v in f.values]
                one = f"({val}=? OR (', '||{val}||', ') LIKE '%, '||?||', %')"
                cond = "(" + " OR ".join([one] * len(vals)) + ")"
                a = [cf_id] + [x for v in vals for x in (v, v)]
                add(("NOT " if f.op == "!" else "") + exists.format(cond=cond), a)
            continue
        kind = qmod.FIELDS[f.field][1]
        if kind == "id":
            vals = [v.lstrip("#") for v in f.values]
            if f.op != "=" or not vals or not all(v.isdigit() for v in vals):
                errors.append({"token": f.raw, "code": "bad_value"})
                continue
            add(*_in("id", [int(v) for v in vals]))
            continue
        if kind == "date":
            col, is_dt = _DATE_COLS[f.field]
            _fname, code = qmod._date_value(f.field, f.values, errors, f.raw)
            if code is None:
                continue
            if f.op == "!":
                errors.append({"token": f.raw, "code": "bad_value"})
                continue
            try:
                add(*_date_sql(col, is_dt, code, today))
            except ValueError:
                errors.append({"token": f.raw, "code": "bad_value"})
            continue
        if kind == "project":
            if len(f.values) != 1 or f.op != "=":
                errors.append({"token": f.raw, "code": "bad_value"})
                continue
            v = f.values[0]
            hits = meta._find(meta.projects, v, extra_keys=("identifier",)) if not v.isdigit() else []
            pid = int(v) if v.isdigit() else (hits[0]["id"] if len(hits) == 1 else None)
            if pid is None:
                errors.append({"token": f.raw, "code": "unknown_value", "value": v})
                continue
            project_scope = pid
            continue
        if f.field == "subproject":
            sub_filter = f
            continue
        if kind == "status":
            has_status = True
            if skip_status:
                continue
            if f.op == "o":
                add("is_closed=0", [])
            elif f.op == "c":
                add("is_closed=1", [])
            elif f.op in ("=", "!") and f.values:
                ids = qmod._resolve_list(meta, "status", f.values, errors, f.raw)
                if ids is None:
                    continue
                f.resolved = ids
                add(*_in("status_id", [int(i) for i in ids], negate=f.op == "!"))
            continue
        if kind == "number":
            if len(f.values) != 1:
                errors.append({"token": f.raw, "code": "bad_value"})
                continue
            v = f.values[0]
            m = qmod._RANGE.match(v)
            if m and all(x.strip().isdigit() for x in m.groups()):
                add("done_ratio BETWEEN ? AND ?", [int(m.group(1)), int(m.group(2))])
                continue
            m = qmod._OP_PREFIX.match(v)
            if m and m.group(2).strip().isdigit():
                add(f"done_ratio {m.group(1)} ?", [int(m.group(2))])
            elif v.isdigit():
                add("done_ratio = ?", [int(v)])
            else:
                errors.append({"token": f.raw, "code": "bad_value"})
            continue
        col = _LIST_COLS[f.field]
        if f.op == "*":
            add(f"{col} IS NOT NULL", [])
            continue
        if f.op == "!*":
            add(f"{col} IS NULL", [])
            continue
        if qmod.field_key_priority(f):
            ids = qmod._resolve_priority_values(f, meta, errors)
        else:
            ids = qmod._resolve_list(meta, f.field, f.values, errors, f.raw)
        if ids is None:
            continue
        f.resolved = ids
        vals = []
        for i in ids:
            if i == "me":
                if me_id is None:
                    errors.append({"token": f.raw, "code": "unknown_value", "value": "me"})
                    vals = None
                    break
                vals.append(int(me_id))
            else:
                vals.append(int(i))
        if vals is None or not vals:
            continue
        add(*_in(col, vals, negate=f.op == "!"))

    if project_scope is not None:
        if sub_filter is not None and sub_filter.op == "!*":
            add("project_id = ?", [project_scope])
        elif sub_filter is not None and sub_filter.op in ("=", "!") and sub_filter.values:
            subs = [int(v.lstrip("#")) for v in sub_filter.values if v.lstrip("#").isdigit()]
            if sub_filter.op == "=":
                add(*_in("project_id", [project_scope] + subs))
            else:
                keep = [p for p in _descendants(meta.projects, project_scope) if p not in subs]
                add(*_in("project_id", keep))
        else:
            add(*_in("project_id", _descendants(meta.projects, project_scope)))
    elif sub_filter is not None:
        errors.append({"token": sub_filter.raw, "code": "bad_value"})

    if not has_status and not skip_status and default_open:
        add("is_closed=0", [])
    for t in parsed.terms:
        add(*term_sql(t))
    return (" AND ".join(clauses) or "1=1"), args, errors, has_status


SORT_COLS = {
    "id": "id", "subject": "subject", "status": "status_id", "priority": "priority_id",
    "assigned_to": "assigned_to_name", "author": "author_name", "updated_on": "updated_on",
    "created_on": "created_on", "due_date": "due_date", "start_date": "start_date",
    "tracker": "tracker_name", "project": "project_name", "done_ratio": "done_ratio",
    "fixed_version": "fixed_version_name", "category": "category_name",
}


RELEVANCE = "relevance"
# bm25 の列の重み（件名 > 説明 > コメント）
_BM25 = "bm25(issues_fts, 4.0, 1.0, 0.5)"


def is_relevance(sort):
    return (sort or "").partition(":")[0] == RELEVANCE


def rank_match(parsed):
    """関連度順の材料: (件名に含むか数える肯定キーワード, bm25 用の MATCH 式または None)。無ければ None。

    日本語は 2 文字の語（「障害」「設計」）が多く、trigram の MATCH に乗らない。
    そのため件名に含むキーワードの数を第 1 キー、3 文字以上の語の bm25 を第 2 キーにする。
    """
    words = [t.text for t in parsed.terms if not t.negated]
    if not words:
        return None
    long_words = [w for w in words if len(w) >= 3]
    return words, (" OR ".join(_fts_phrase(w) for w in long_words) or None)


def order_by(sort):
    key, _, direction = qmod.sort_param(sort).partition(":")
    col = SORT_COLS[key]
    d = "DESC" if direction == "desc" else "ASC"
    return f"ORDER BY {col} IS NULL, {col} {d}, id DESC"


class _Web:
    """Just enough of RedmineClient for ``issues.summary``."""

    def __init__(self, base_url):
        self.base_url = (base_url or "").rstrip("/")

    def web_url(self, kind, ident):
        import urllib.parse
        return f"{self.base_url}/{kind}/{urllib.parse.quote(str(ident), safe='')}"


def summaries(conn, rows):
    from .issues import summary

    web = _Web(get_info(conn, "baseUrl"))
    return [summary(web, json.loads(r["raw"])) for r in rows]


def select(conn, where, args, sort, offset=0, limit=25, rank=None):
    """``sort`` が relevance で ``rank``（``rank_match`` の戻り値）があれば関連度順。無ければ更新日の新しい順。"""
    total = conn.execute(f"SELECT COUNT(*) FROM issues WHERE {where}", args).fetchone()[0]
    if is_relevance(sort) and rank:
        words, match = rank
        hits = " + ".join(["(instr(lower(subject), lower(?)) > 0)"] * len(words))
        if match:
            join = (f" LEFT JOIN (SELECT rowid AS rid, {_BM25} AS score FROM issues_fts"
                    f" WHERE issues_fts MATCH ?) r ON r.rid = issues.id")
            score, jargs = "r.score IS NULL, r.score,", [match]
        else:
            join, score, jargs = "", "", []
        rows = conn.execute(
            f"SELECT raw FROM issues{join} WHERE {where}"
            f" ORDER BY ({hits}) DESC, {score} updated_on DESC, id DESC LIMIT ? OFFSET ?",
            jargs + args + list(words) + [int(limit), int(offset)],
        ).fetchall()
    else:
        order = order_by("updated_on:desc" if is_relevance(sort) else sort)
        rows = conn.execute(
            f"SELECT raw FROM issues WHERE {where} {order} LIMIT ? OFFSET ?",
            args + [int(limit), int(offset)],
        ).fetchall()
    return summaries(conn, rows), int(total)


# ---------------------------------------------------------------------------
# 似たチケット（SPEC-local-index §9 L3）
# ---------------------------------------------------------------------------

_WORD = None
SIMILAR_MAX_GRAMS = 80


def _grams(text, out, cap):
    """記号で区切った語ごとに、英数字は語のまま、それ以外は 3 文字ずつずらして ``out`` に足す。"""
    import re

    global _WORD
    if _WORD is None:
        _WORD = re.compile(r"[^\W_]+")
    for w in _WORD.findall(text or ""):
        if len(out) >= cap:
            return
        if w.isdigit() or len(w) < 3:
            continue
        if w.isascii():
            out.setdefault(w.lower(), None)
            continue
        for i in range(len(w) - 2):
            g = w[i:i + 3]
            if not g.isdigit():
                out.setdefault(g.lower(), None)
            if len(out) >= cap:
                return


_URL = None


def _strip_urls(text):
    """URL とメールアドレスを消す（https や teams のような語で似ていると判定しないため）。"""
    import re

    global _URL
    if _URL is None:
        _URL = re.compile(r"(?:https?|ftp|file)://\S+|\\\\\S+|[\w.+-]+@[\w-]+\.[\w.]+")
    return _URL.sub(" ", text or "")


def similar_match(subject, description):
    """件名と説明の先頭から作る OR の MATCH 式。件名を優先して最大 ``SIMILAR_MAX_GRAMS`` 語。"""
    grams = {}
    _grams(subject, grams, SIMILAR_MAX_GRAMS)
    _grams(_strip_urls(description)[:500], grams, SIMILAR_MAX_GRAMS)
    return " OR ".join(_fts_phrase(g) for g in grams) or None


def common_parts(a, b, min_len=3, most=3):
    """2 つの件名に共通する部分を、記号で切った 3 文字以上の語にして長い順に最大 ``most`` 個。"""
    import difflib
    import re

    a, b = a or "", b or ""
    sm = difflib.SequenceMatcher(None, a.lower(), b.lower(), autojunk=False)
    parts = []
    for m in sm.get_matching_blocks():
        for w in re.findall(r"[^\W_]+(?:[_/][^\W_]+)*", a[m.a:m.a + m.size]):
            if len(w) >= min_len and not w.isdigit() and not any(w in p for p in parts):
                parts = [p for p in parts if p not in w] + [w]
    return sorted(parts, key=len, reverse=True)[:most]


def similar(conn, issue_id, subject, description, limit=5):
    """FTS5 の bm25 で似たチケットを上位 ``limit`` 件。本人は除く。完了チケットも含める（過去の事例として）。"""
    match = similar_match(subject, description)
    if not match:
        return []
    rows = conn.execute(
        f"SELECT issues.raw, issues.subject, s.score,"
        f" snippet(issues_fts, -1, '[', ']', '…', 12) AS snip"
        f" FROM (SELECT rowid AS rid, {_BM25} AS score FROM issues_fts WHERE issues_fts MATCH ?"
        f" ORDER BY score LIMIT ?) s JOIN issues ON issues.id = s.rid"
        f" JOIN issues_fts ON issues_fts.rowid = s.rid AND issues_fts MATCH ?"
        f" WHERE issues.id <> ? ORDER BY s.score",
        [match, int(limit) + 1, match, int(issue_id)],
    ).fetchall()
    out = []
    for r, item in zip(rows, summaries(conn, rows)):
        item["score"] = round(-float(r["score"]), 3)  # 大きいほど似ている
        item["common"] = common_parts(subject, r["subject"])
        item["snippet"] = None if item["common"] else (r["snip"] or None)
        out.append(item)
    return out[:int(limit)]


def history(conn, issue_ids, completed_status_ids):
    """``issues.history_of`` from the copied journals; None for issues not synced yet."""
    from .issues import history_of

    out = {}
    for iid in issue_ids:
        row = conn.execute("SELECT journals_synced_at FROM issues WHERE id=?", (iid,)).fetchone()
        if row is None or not row["journals_synced_at"]:
            out[iid] = None
            continue
        js = conn.execute(
            "SELECT id, user_id, user_name, created_on, notes, details FROM journals"
            " WHERE issue_id=? ORDER BY id", (iid,)).fetchall()
        out[iid] = history_of([
            {"id": j["id"], "user": {"id": j["user_id"], "name": j["user_name"]},
             "created_on": j["created_on"], "notes": j["notes"],
             "details": json.loads(j["details"] or "[]")}
            for j in js
        ], completed_status_ids)
    return out


def status_summary(conn):
    """Per-root sync state and the copy's size, for the UI and the MCP result."""
    empty = {"issues": 0, "roots": [], "syncedAt": None}
    if conn is None:
        return empty
    try:
        roots = []
        for r in conn.execute("SELECT * FROM sync_state ORDER BY root_id").fetchall():
            n = conn.execute("SELECT COUNT(*) FROM issues WHERE root_id=?", (r["root_id"],)).fetchone()[0]
            roots.append({
                "rootId": r["root_id"], "issues": n, "lastSyncedAt": r["last_synced_at"],
                "lastUpdatedOn": r["last_updated_on"], "lastFullCheck": r["last_full_check"],
                "lastError": r["last_error"], "consecutiveFailures": r["consecutive_failures"],
            })
        synced = [r["lastSyncedAt"] for r in roots if r["lastSyncedAt"]]
        pending = conn.execute("SELECT COUNT(*) FROM issues WHERE journals_synced_at IS NULL").fetchone()[0]
        return {
            "issues": conn.execute("SELECT COUNT(*) FROM issues").fetchone()[0],
            "journalsPending": pending,
            "roots": roots,
            "syncedAt": min(synced) if synced and len(synced) == len(roots) else None,
        }
    except sqlite3.OperationalError:
        return empty


def require_ready(sync_roots):
    if not sync_roots:
        raise ToolError(
            "no projects are selected for sync: choose them in the Redmine Board settings",
            code="sync_not_configured",
        )
