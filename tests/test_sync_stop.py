"""Stopping the scheduler and an in-progress sync (stdlib only)."""

import os
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rb_core import index, settings, sync  # noqa: E402

CRON_NAME = "redmine-board-sync-cron"


def cron_threads():
    return [t for t in threading.enumerate() if t.name == CRON_NAME and t.is_alive()]


def make_issue(iid):
    return {
        "id": iid,
        "project": {"id": 1, "name": "Alpha"},
        "status": {"id": 1, "name": "New", "is_closed": False},
        "subject": f"Issue {iid}",
        "updated_on": "2026-11-01T00:00:00Z",
    }


class SyncStopCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["REDMINE_BOARD_DATA_DIR"] = self.tmp.name
        cancel = getattr(sync, "_cancel", None)
        if cancel is not None:
            cancel.clear()

    def tearDown(self):
        stop = getattr(sync, "stop_scheduler", None)
        if stop is not None:
            stop(timeout=0.5)
        cancel = getattr(sync, "_cancel", None)
        if cancel is not None:
            cancel.clear()
        os.environ.pop("REDMINE_BOARD_DATA_DIR", None)
        self.tmp.cleanup()

    def wait_idle(self):
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            if not sync.progress()["running"]:
                return
            time.sleep(0.01)
        self.fail("sync did not finish within two seconds")

    def assert_lock_free(self):
        with index.write_lock() as got:
            self.assertTrue(got)


class SchedulerStopTests(SyncStopCase):
    def test_scheduler_thread_ends_after_stop(self):
        self.assertTrue(sync.start_scheduler(lambda: None, interval=60, first_delay=60))
        self.assertEqual(len(cron_threads()), 1)
        sync.stop_scheduler(timeout=1)
        self.assertEqual(cron_threads(), [])
        sync.stop_scheduler(timeout=0.1)
        self.assertEqual(cron_threads(), [])

    def test_start_stop_start_leaves_exactly_one_scheduler(self):
        self.assertTrue(sync.start_scheduler(lambda: None, interval=60, first_delay=60))
        sync.stop_scheduler(timeout=1)
        self.assertTrue(sync.start_scheduler(lambda: None, interval=60, first_delay=60))
        self.assertFalse(sync.start_scheduler(lambda: None, interval=60, first_delay=60))
        self.assertEqual(len(cron_threads()), 1)


class BlockingFirstClient:
    base_url = "http://sync.test"

    def __init__(self):
        self.lock = threading.Lock()
        self.calls = []
        self.entered = threading.Event()
        self.release = threading.Event()

    def get(self, path, params=None):
        with self.lock:
            self.calls.append(path)
            count = len(self.calls)
        if count == 1:
            self.entered.set()
            self.release.wait(2)
        if path == "/issue_statuses.json":
            return {"issue_statuses": []}
        if path == "/issues.json":
            return {"issues": [], "total_count": 0}
        return {"issue": {"journals": []}}


class JournalBlockingClient:
    base_url = "http://sync.test"

    def __init__(self):
        self.lock = threading.Lock()
        self.calls = []
        self.started_journals = 0
        self.two_journals_started = threading.Event()
        self.release = threading.Event()

    def get(self, path, params=None):
        with self.lock:
            self.calls.append(path)
        if path == "/issue_statuses.json":
            return {"issue_statuses": []}
        if path == "/issues.json":
            return {"issues": [make_issue(i) for i in (1, 2, 3)], "total_count": 3}
        if path.startswith("/issues/"):
            with self.lock:
                self.started_journals += 1
                if self.started_journals == 2:
                    self.two_journals_started.set()
            self.release.wait(2)
            return {"issue": {"journals": []}}
        return {}

    def journal_calls(self):
        with self.lock:
            return [p for p in self.calls if p.startswith("/issues/")]


class SyncCancellationTests(SyncStopCase):
    def test_running_sync_makes_no_more_requests_after_stop(self):
        settings.save(sync_roots=[1])
        client = BlockingFirstClient()
        self.assertTrue(sync.start_background(lambda: client))
        self.assertTrue(client.entered.wait(1))

        sync.stop_scheduler(timeout=0.5)
        with client.lock:
            calls_at_stop = len(client.calls)
        client.release.set()
        self.wait_idle()

        with client.lock:
            self.assertEqual(len(client.calls), calls_at_stop)
        self.assertFalse(sync.progress()["running"])
        self.assert_lock_free()

    def test_journal_workers_make_no_more_requests_after_stop(self):
        settings.save(sync_roots=[1])
        client = JournalBlockingClient()
        self.assertTrue(sync.start_background(lambda: client))
        self.assertTrue(client.two_journals_started.wait(1))

        sync.stop_scheduler(timeout=0.5)
        client.release.set()
        self.wait_idle()

        self.assertEqual(len(client.journal_calls()), 2)
        self.assertFalse(sync.progress()["running"])
        self.assert_lock_free()
        conn = index.connect(readonly=True)
        try:
            marked = conn.execute(
                "SELECT COUNT(*) FROM issues WHERE journals_synced_at IS NOT NULL"
            ).fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(marked, 0)

    def test_manual_sync_works_after_the_scheduler_starts_again(self):
        settings.save(sync_roots=[1])
        sync.stop_scheduler(timeout=0.5)
        self.assertTrue(sync.start_scheduler(lambda: None, interval=60, first_delay=60))
        client = BlockingFirstClient()
        client.release.set()

        self.assertTrue(sync.start_background(lambda: client))
        self.wait_idle()
        with client.lock:
            self.assertIn("/issues.json", client.calls)
        self.assertFalse(sync.progress()["running"])


if __name__ == "__main__":
    unittest.main()
