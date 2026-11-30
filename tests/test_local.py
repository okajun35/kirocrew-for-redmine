"""Local index: sync, search and board from SQLite (SPEC-local-index)."""

import datetime as dt
import os
import stat
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_core import CoreCase  # noqa: E402
from rb_core import index, local, query as qmod, settings, sync  # noqa: E402
from rb_core.util import ToolError  # noqa: E402


class LocalCase(CoreCase):
    def setUp(self):
        super().setUp()
        settings.save(base_url=self.fake.base, api_key="k" * 40)

    def synced(self, roots=(1, 2), policy=None, journals=True):
        settings.save(sync_roots=list(roots), closed_policy=policy)
        return sync.run(self.client, journals=journals)

    def issue_requests(self):
        return [r for r in self.fake.requests if r[1] == "/issues.json"]


class SyncTests(LocalCase):
    def test_not_configured(self):
        with self.assertRaises(ToolError) as cm:
            local.search(self.client, "")
        self.assertEqual(cm.exception.code, "sync_not_configured")

    def test_first_sync_copies_every_status_and_comments(self):
        res = self.synced()
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["issues"], 30)
        self.assertEqual(res["journals"], 30)
        self.assertEqual(res["journalsPending"], 0)
        mode = stat.S_IMODE(os.stat(index.db_path()).st_mode)
        self.assertEqual(mode, 0o600)
        first = [r for r in self.issue_requests() if r[2].get("project_id") == "1"][0][2]
        self.assertEqual((first["subproject_id"], first["status_id"], first["sort"]),
                         ("*", "*", "updated_on:asc"))

    def test_is_closed_missing_on_issue_status(self):
        # Redmine before 5.1 has no is_closed on an issue's status; the status list has it
        for it in self.fake.issues.values():
            it["status"] = {k: v for k, v in it["status"].items() if k != "is_closed"}
        self.synced()
        self.assertEqual(local.search(self.client, "")["total"], 20)
        self.assertEqual(local.search(self.client, "status:closed")["total"], 10)
        res = local.search(self.client, "status:closed", limit=1)
        self.assertTrue(res["issues"][0]["status"]["isClosed"])

    def test_incremental_uses_updated_on_floor(self):
        self.synced()
        self.fake.requests.clear()
        self.fake.issues[3]["subject"] = "renamed issue"
        self.fake.issues[3]["updated_on"] = "2026-12-01T00:00:00Z"
        sync.run(self.client)
        params = [r[2] for r in self.issue_requests()]
        self.assertTrue(all(p.get("updated_on", "").startswith(">=") for p in params), params)
        self.assertEqual(local.search(self.client, "renamed status:*")["total"], 1)

    def test_policy_none_and_recent_year(self):
        res = self.synced(policy="none")
        self.assertEqual(res["issues"], 20)  # 10 of 30 are closed
        conn = index.connect()
        conn.execute("UPDATE sync_state SET last_full_check=NULL")
        conn.commit()
        conn.close()
        for it in self.fake.issues.values():
            if it["status"]["is_closed"] and it["id"] != 2:
                it["updated_on"] = "2020-01-01T00:00:00Z"
        settings.save(closed_policy="recent_year")
        res = sync.run(self.client, full=True)
        self.assertEqual(res["issues"], 21)

    def test_issue_closed_later_drops_out_under_policy_none(self):
        self.synced(policy="none")
        self.fake.issues[1]["status"] = {"id": 5, "name": "Closed", "is_closed": True}
        self.fake.issues[1]["updated_on"] = "2026-12-02T00:00:00Z"
        res = sync.run(self.client)
        self.assertEqual(res["issues"], 19)

    def test_daily_check_removes_deleted_issues(self):
        self.synced()
        del self.fake.issues[4]
        res = sync.run(self.client, full=True)
        self.assertEqual(res["issues"], 29)

    def test_unselected_root_is_removed(self):
        self.synced()
        res = self.synced(roots=(1,))
        self.assertEqual(res["issues"], 15)
        self.assertEqual([r["rootId"] for r in res["roots"]], [1])

    def test_failure_is_recorded(self):
        self.synced(journals=False)
        self.client._key = "bad"
        res = sync.run(self.client)
        self.assertFalse(res["ok"])
        self.assertEqual({r["consecutiveFailures"] for r in res["roots"]}, {1})
        self.assertEqual(res["roots"][0]["lastError"], "redmine_unauthorized")
        self.assertEqual(res["issues"], 30)  # the copy stays usable

    def test_busy_lock(self):
        settings.save(sync_roots=[1])
        with index.write_lock() as got:
            self.assertTrue(got)
            self.assertEqual(sync.run(self.client)["code"], "sync_busy")

    def test_server_change_clears_copy(self):
        self.synced()
        settings.save(base_url="https://other.example")
        self.assertEqual(settings.view()["syncRoots"], [])
        conn = index.connect()
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM issues").fetchone()[0], 0)
        conn.close()

    def test_settings_validation(self):
        with self.assertRaises(ToolError):
            settings.save(sync_roots=["1"])
        with self.assertRaises(ToolError):
            settings.save(closed_policy="some")
        self.assertEqual(settings.view()["closedPolicy"], "all")

    def test_counts_and_estimate(self):
        counts = sync.project_counts(self.client, [1, 2])
        self.assertEqual(counts["1"], {"all": 15, "open": 10})
        self.assertEqual(sync.estimate(946), 60)


class LocalSearchTests(LocalCase):
    def setUp(self):
        super().setUp()
        self.synced()
        self.fake.requests.clear()

    def total(self, expr):
        res = local.search(self.client, expr)
        self.assertEqual(res["errors"], [], res["errors"])
        return res["total"]

    def test_default_open_and_status_star(self):
        self.assertEqual(self.total(""), 20)
        self.assertEqual(self.total("status:*"), 30)
        self.assertEqual(self.total("status:closed"), 10)
        self.assertEqual(self.total('status:"In Progress"'), 10)
        self.assertEqual(self.total("-status:New status:*"), 20)

    def test_no_issue_requests_to_redmine(self):
        local.search(self.client, "status:* misc -ログイン assignee:me")
        self.assertEqual(self.issue_requests(), [])

    def test_keywords_and_and_not_in_one_query(self):
        self.assertEqual(self.total("ログイン status:*"), 6)
        self.assertEqual(self.total("Issue ログイン status:*"), 6)
        self.assertEqual(self.total("Issue -ログイン status:*"), 24)
        # comments are searchable once synced
        self.assertEqual(self.total("keyword-in-note status:*"), 1)

    def test_short_keyword_uses_like(self):
        # trigram FTS5 ignores terms under 3 characters (SPEC-local-index §7)
        self.assertEqual(self.total("ログ status:*"), 6)

    def test_fields(self):
        self.assertEqual(self.total("assignee:me status:*"), 7)
        self.assertEqual(self.total("assignee:none status:*"), 23)
        self.assertEqual(self.total("project:alpha status:*"), 15)
        self.assertEqual(self.total("version:1 status:*"), 15)
        self.assertEqual(self.total("id:1,2,3 status:*"), 3)
        self.assertEqual(self.total("tracker:Bug status:*"), 30)
        self.assertEqual(self.total("priority:>=Normal status:*"), 30)
        self.assertEqual(self.total("priority:High status:*"), 0)

    def test_dates(self):
        self.assertEqual(self.total("updated:2026-11-02..2026-11-03 status:*"), 4)
        self.assertEqual(self.total("created:2026-11-01 status:*"), 30)

    def test_sort_and_paging(self):
        res = local.search(self.client, "status:*", sort="id:asc", offset=5, limit=3)
        self.assertEqual([i["id"] for i in res["issues"]], [6, 7, 8])
        self.assertTrue(res["issues"][0]["url"].endswith("/issues/6"))
        self.assertEqual(res["source"], "local")
        self.assertIsNotNone(res["sync"]["syncedAt"])

    def test_unknown_value_is_error(self):
        res = local.search(self.client, "status:Nope")
        self.assertEqual(res["errors"][0]["code"], "unknown_value")

    def test_direct_id_still_reads_redmine(self):
        res = local.search(self.client, "#5")
        self.assertEqual(res["direct"], 5)

    def test_history_from_copy(self):
        res = local.search(self.client, "id:7 status:*", history=True)
        self.assertEqual(res["issues"][0]["history"]["commentCount"], 1)
        self.assertFalse([r for r in self.fake.requests if r[1].startswith("/issues/")])

    def test_detail_read_refreshes_copy(self):
        from rb_core import issues
        self.fake.issues[9]["subject"] = "fresh subject"
        issues.get_issue(self.client, 9)
        self.assertEqual(self.total("fresh status:*"), 1)

    def test_board_axes(self):
        b = local.board(self.client, "", axis="status")
        self.assertEqual([c["total"] for c in b["columns"]], [10, 10, 10])
        b = local.board(self.client, "status:open", axis="status")
        self.assertEqual(len(b["columns"]), 2)
        b = local.board(self.client, "", axis="stage")
        self.assertEqual({c["key"]: c["total"] for c in b["columns"]},
                         {"todo": 10, "doing": 10, "review": 0, "done": 10})
        b = local.board(self.client, "status:*", axis="assignee", per_column=2)
        self.assertEqual(b["columns"][0]["assigneeId"], 7)
        self.assertEqual((b["columns"][0]["total"], len(b["columns"][0]["issues"])), (7, 2))
        self.assertIsNone(b["columns"][-1]["assigneeId"])


class DateBoundsTests(unittest.TestCase):
    def test_codes(self):
        today = dt.date(2026, 11, 26)  # Thursday
        b = index.date_bounds
        self.assertEqual(b("w", today)[1:], (dt.date(2026, 11, 23), dt.date(2026, 11, 29)))
        self.assertEqual(b("lm", today)[1:], (dt.date(2026, 10, 1), dt.date(2026, 10, 31)))
        self.assertEqual(b(">t-7", today), ("between", dt.date(2026, 11, 19), today))
        self.assertEqual(b("<t+0", today), ("<", today, None))
        self.assertEqual(b(">=2026-01-01", today), (">=", dt.date(2026, 1, 1), None))

    def test_compile_project_includes_children(self):
        meta = qmod.Meta()
        meta.projects = [{"id": 54, "identifier": "p66", "name": "66"},
                         {"id": 55, "identifier": "c1", "name": "c1", "parentId": 54},
                         {"id": 56, "identifier": "c2", "name": "c2", "parentId": 55}]
        where, args, _e, _s = index.compile_where(qmod.parse("project:p66"), meta)
        self.assertIn("project_id IN", where)
        self.assertEqual(sorted(a for a in args if isinstance(a, int)), [54, 55, 56])
        where, args, _e, _s = index.compile_where(qmod.parse("project:p66 subproject:none"), meta)
        self.assertIn("project_id = ?", where)


if __name__ == "__main__":
    unittest.main()
