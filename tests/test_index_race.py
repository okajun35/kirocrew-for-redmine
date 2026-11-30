"""Read-only access while the first writer is still creating the SQLite schema."""

import os
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rb_core import index, local, settings  # noqa: E402
from rb_core.util import ToolError  # noqa: E402


class ReadonlyRaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["REDMINE_BOARD_DATA_DIR"] = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()
        os.environ.pop("REDMINE_BOARD_DATA_DIR", None)

    def test_schema_creation_window_is_pending_not_an_error(self):
        real_connect = index.sqlite3.connect
        file_created = threading.Event()
        release_writer = threading.Event()
        writer_errors = []

        def paused_connect(*args, **kwargs):
            if not kwargs.get("uri"):
                file_created.set()
                if not release_writer.wait(2):
                    raise RuntimeError("test writer was not released")
            return real_connect(*args, **kwargs)

        def writer():
            try:
                conn = index.connect()
                conn.close()
            except Exception as e:
                writer_errors.append(e)

        with mock.patch.object(index.sqlite3, "connect", side_effect=paused_connect):
            thread = threading.Thread(target=writer)
            thread.start()
            try:
                self.assertTrue(file_created.wait(2))
                conn = index.connect(readonly=True)
                try:
                    st = index.status_summary(conn)
                    self.assertIsNone(conn)
                finally:
                    if conn is not None:
                        conn.close()
                self.assertEqual(st["issues"], 0)
                self.assertEqual(st["roots"], [])
                self.assertIsNone(st["syncedAt"])
            finally:
                release_writer.set()
                thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(writer_errors, [])

    def test_local_reads_report_sync_pending_while_schema_is_missing(self):
        settings.save(sync_roots=[1])
        with open(index.db_path(), "wb"):
            pass
        with self.assertRaises(ToolError) as cm:
            local.search(None, "")
        self.assertEqual(cm.exception.code, "sync_pending")

    def test_status_read_error_is_empty_not_exception(self):
        writer = index.connect()
        writer.close()
        conn = index.connect(readonly=True)
        self.assertIsNotNone(conn)
        writer = index.connect()
        writer.execute("DROP TABLE sync_state")
        writer.commit()
        writer.close()
        try:
            st = index.status_summary(conn)
        finally:
            conn.close()
        self.assertEqual(st["issues"], 0)
        self.assertEqual(st["roots"], [])
        self.assertIsNone(st["syncedAt"])



if __name__ == "__main__":
    unittest.main()
