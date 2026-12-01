"""Page -> agent hand-off: "what the Redmine Board page is showing now".

The page's main fetch (list, board or WBS) carries ``current=1``; the backend
then records the expression, tab and options here. The MCP server reads it so
that "explain this WBS" means the view on screen, not something from memory.
Only the latest view is kept (one user, one page).
"""

import time

from .util import atomic_write_json, data_dir, read_json

TABS = ("list", "board", "wbs")
MAX_EXPR = 2000


def _path():
    return data_dir() / "current-view.json"


def record(tab, expr, **options):
    if tab not in TABS:
        return None
    view = {"tab": tab, "expr": (expr or "")[:MAX_EXPR], "at": int(time.time())}
    view.update({k: v for k, v in options.items() if isinstance(v, (str, int)) and v != ""})
    try:
        atomic_write_json(_path(), view)
    except OSError:
        return None  # best effort: the view itself must not fail because of this
    return view


def read():
    return read_json(_path(), default={}) or {}
