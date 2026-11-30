"""HTTP route table for the Redmine Board page.

Loaded as ``backend.routes:register_routes`` inside a synthetic package rooted
at the app directory, so imports are relative. No path parameters: GET takes
query strings, POST takes a JSON body.
"""

from dataclasses import dataclass
from typing import Callable

from . import handlers
from ..rb_core import sync
from ..rb_core.client import from_settings


@dataclass(frozen=True)
class Route:
    method: str
    path: str
    handler: Callable


def register_routes(ctx):
    sdk = getattr(ctx, "sdk_level", 0)
    if sdk < 1:
        health = getattr(ctx, "health", None)
        if health is not None:
            health.mark_degraded(
                f"redmine-board requires App Kit seam level 1 (owner gate); host provides {sdk}"
            )
    # incremental sync every 15 min while projects are selected (SPEC-local-index §5.2)
    sync.start_scheduler(from_settings)
    return [
        Route("GET", "/health", handlers.health),
        Route("GET", "/settings", handlers.get_settings),
        Route("POST", "/settings", handlers.save_settings),
        Route("POST", "/settings/test", handlers.test_connection),
        Route("GET", "/meta", handlers.meta),
        Route("GET", "/members", handlers.members),
        Route("GET", "/options", handlers.options),
        Route("GET", "/issues", handlers.search_issues),
        Route("GET", "/board", handlers.board),
        Route("GET", "/issue", handlers.get_issue),
        Route("GET", "/similar", handlers.similar_issues),
        Route("GET", "/wbs", handlers.wbs_tree),
        Route("GET", "/version", handlers.version),
        Route("GET", "/views", handlers.list_views),
        Route("GET", "/show", handlers.show_request),
        Route("GET", "/sync/status", handlers.sync_status),
        Route("GET", "/sync/counts", handlers.sync_counts),
        Route("POST", "/issue/status", handlers.update_status),
        Route("POST", "/issue/assignee", handlers.update_assignee),
        Route("POST", "/issue/comment", handlers.add_comment),
        Route("POST", "/views", handlers.save_view),
        Route("POST", "/views/delete", handlers.delete_view),
        Route("POST", "/sync/run", handlers.sync_now),
    ]
