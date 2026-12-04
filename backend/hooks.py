"""Kiro Crew lifecycle hooks for Redmine Board."""

from ..rb_core import sync


async def on_shutdown(ctx):
    try:
        sync.stop_scheduler()
    except Exception:
        pass
