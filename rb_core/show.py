"""Agent -> page hand-off: "show this query on the Redmine Board page".

The MCP server (run by kiro-cli) and the page backend (run by the gateway)
are separate processes that share only the app data directory, so the
request is a small JSON file. The page polls it and applies a newer ``seq``.
"""

import time

from .util import ToolError, atomic_write_json, data_dir, read_json

TABS = ("list", "board", "wbs")
MAX_EXPR = 2000
MAX_COLUMNS = 40
# basic columns, then history columns (need journals; slower). Custom fields: "cf:<id>".
BASIC_COLUMNS = ("id", "subject", "status", "tracker", "priority", "assignee", "author", "created",
                 "start", "due", "doneRatio", "updated", "project", "version", "category")
HISTORY_COLUMNS = ("commentCount", "lastCommentOn", "lastCommentBy", "completedOn", "assigneeChanges")


def _valid_column(c):
    return isinstance(c, str) and (c in BASIC_COLUMNS or c in HISTORY_COLUMNS
                                   or (c.startswith("cf:") and c[3:].isdigit()))


def _path():
    return data_dir() / "show-request.json"


def write_request(expr, tab=None, summary=None, columns=None):
    expr = (expr or "").strip()
    if len(expr) > MAX_EXPR:
        raise ToolError(f"query is longer than {MAX_EXPR} characters", code="bad_value")
    if tab is not None and tab not in TABS:
        raise ToolError(f"tab must be one of {', '.join(TABS)}", code="bad_value")
    if columns is not None:
        if not isinstance(columns, list) or len(columns) > MAX_COLUMNS or not all(_valid_column(c) for c in columns):
            raise ToolError("columns must be an array of valid column keys", code="bad_value")
    # milliseconds: the page compares seq as a JS number (exact below 2**53)
    req = {"seq": time.time_ns() // 1_000_000, "expr": expr, "tab": tab, "summary": (summary or "")[:200]}
    if columns:
        req["columns"] = list(dict.fromkeys(columns))
    atomic_write_json(_path(), req)
    return req


def read_request():
    return read_json(_path(), default={}) or {}
