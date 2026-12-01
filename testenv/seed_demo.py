#!/usr/bin/env python3
"""Seed a fresh English Redmine 6 instance for the redmine-board demo video.

Usage:
    python3 testenv/seed_demo.py <base_url> <admin_key_file> <out_env_json> [--today YYYY-MM-DD]

The script creates the fictional Web Store and Mobile App projects, four users,
a Release 2.0 WBS tree covering all five health states, overdue bugs assigned to
Alex, past incidents for similar-issue search, relations, and comments written
through the REST API as the users who supposedly wrote them. It is stdlib only.

All dates are relative to --today (default: the local date). The output env JSON
contains API keys and is written only to the requested path; nothing secret is
printed. The script refuses to run when either demo project already exists.
"""
import argparse
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

PASSWORD = "demo-password-123"
PROJECT_IDS = ("web-store", "mobile-app")


def api(base, key, method, path, body=None):
    req = urllib.request.Request(base + path, method=method)
    req.add_header("X-Redmine-API-Key", key)
    req.add_header("Content-Type", "application/json")
    data = json.dumps(body).encode() if body is not None else None
    try:
        with urllib.request.urlopen(req, data, timeout=30) as r:
            raw = r.read()
            return r.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read() or b"{}"
        try:
            payload = json.loads(raw)
        except Exception:
            payload = {"raw": raw.decode("utf-8", "replace")[:300]}
        return e.code, payload
    except urllib.error.URLError as e:
        raise SystemExit(f"FAILED {method} {path}: {e.reason}")


def must(status, body, what):
    if status >= 300:
        raise SystemExit(f"FAILED {what}: HTTP {status} {json.dumps(body, ensure_ascii=False)[:500]}")
    return body


def read_key(path):
    key = open(path).read().strip()
    if key.startswith("KEY="):
        key = key[4:].strip()
    if not key:
        raise SystemExit(f"admin key file is empty: {path}")
    return key


def name_map(rows):
    return {r["name"]: r["id"] for r in rows}


def ensure_user(base, admin_key, login, firstname, lastname, mail):
    payload = {"user": {
        "login": login, "firstname": firstname, "lastname": lastname,
        "mail": mail, "password": PASSWORD, "must_change_passwd": False,
    }}
    st, b = api(base, admin_key, "POST", "/users.json", payload)
    if st < 300:
        uid = b["user"]["id"]
    elif st == 422:
        q = urllib.parse.urlencode({"name": login})
        st, b = api(base, admin_key, "GET", f"/users.json?{q}")
        found = [u for u in must(st, b, f"find user {login}").get("users", []) if u.get("login") == login]
        if not found:
            raise SystemExit(f"FAILED user {login}: login or mail is already in use")
        uid = found[0]["id"]
        st, b = api(base, admin_key, "PUT", f"/users/{uid}.json", payload)
        must(st, b, f"update user {login}")
    else:
        must(st, b, f"user {login}")
    st, b = api(base, admin_key, "GET", f"/users/{uid}.json?include=api_key")
    user = must(st, b, f"api key for {login}")["user"]
    if not user.get("api_key"):
        raise SystemExit(f"FAILED user {login}: REST API key was not returned")
    return {"login": login, "id": uid, "api_key": user["api_key"]}


def iso(today, offset):
    return (today + dt.timedelta(days=offset)).isoformat()


def main():
    parser = argparse.ArgumentParser(description="Seed the English redmine-board demo Redmine")
    parser.add_argument("base_url")
    parser.add_argument("admin_key_file")
    parser.add_argument("out_env_json")
    parser.add_argument("--today", default=dt.date.today().isoformat())
    args = parser.parse_args()

    base = args.base_url.rstrip("/")
    try:
        today = dt.date.fromisoformat(args.today)
    except ValueError:
        raise SystemExit(f"--today must be YYYY-MM-DD: {args.today}")
    admin_key = read_key(args.admin_key_file)

    def day(offset):
        return iso(today, offset)

    st, current = api(base, admin_key, "GET", "/users/current.json")
    current_user = must(st, current, "current admin user")["user"]
    if not current_user.get("admin"):
        raise SystemExit("the key in admin_key_file does not belong to an administrator")

    for ident in PROJECT_IDS:
        st, b = api(base, admin_key, "GET", f"/projects/{ident}.json")
        if st == 200:
            raise SystemExit(
                f"demo project '{ident}' already exists; recreate the demo Redmine container and run again"
            )
        if st != 404:
            must(st, b, f"check project {ident}")

    statuses = must(*api(base, admin_key, "GET", "/issue_statuses.json"), "issue statuses")["issue_statuses"]
    trackers = must(*api(base, admin_key, "GET", "/trackers.json"), "trackers")["trackers"]
    priorities = must(*api(base, admin_key, "GET", "/enumerations/issue_priorities.json"), "priorities")["issue_priorities"]
    roles = must(*api(base, admin_key, "GET", "/roles.json"), "roles")["roles"]
    status_id = name_map(statuses)
    tracker_id = name_map(trackers)
    priority_id = name_map(priorities)
    role_id = name_map(roles)
    missing = [s for s in ("New", "In Progress", "Resolved", "Feedback", "Closed", "Rejected") if s not in status_id]
    if missing:
        raise SystemExit(f"missing issue statuses: {', '.join(missing)}")
    for collection, needed in (
        (tracker_id, ("Bug", "Feature", "Support")),
        (priority_id, ("Low", "Normal", "High", "Urgent", "Immediate")),
        (role_id, ("Developer", "Reporter")),
    ):
        missing = [n for n in needed if n not in collection]
        if missing:
            raise SystemExit(f"missing required Redmine defaults: {', '.join(missing)}")

    admin_login = current_user.get("login") or "admin"
    st, b = api(base, admin_key, "PUT", "/users/1.json", {"user": {
        "firstname": "Alex", "lastname": "Morgan", "mail": "alex.morgan@example.com",
        "password": PASSWORD, "must_change_passwd": False,
    }})
    must(st, b, "rename admin user")

    people = {
        "alex": {"login": admin_login, "id": 1, "api_key": admin_key},
        "priya": ensure_user(base, admin_key, "priya.shah", "Priya", "Shah", "priya.shah@example.com"),
        "ken": ensure_user(base, admin_key, "ken.ito", "Ken", "Ito", "ken.ito@example.com"),
        "maria": ensure_user(base, admin_key, "maria.lopez", "Maria", "Lopez", "maria.lopez@example.com"),
    }

    tracker_ids = [tracker_id[n] for n in ("Bug", "Feature", "Support")]
    projects = {}
    for ident, name in (("web-store", "Web Store"), ("mobile-app", "Mobile App")):
        st, b = api(base, admin_key, "POST", "/projects.json", {"project": {
            "name": name, "identifier": ident, "is_public": True,
            "enabled_module_names": ["issue_tracking", "time_tracking"],
            "tracker_ids": tracker_ids,
        }})
        projects[ident] = must(st, b, f"project {name}")["project"]

    role_names = {"alex": ["Developer"], "priya": ["Developer"], "ken": ["Developer"], "maria": ["Reporter"]}
    for project in projects.values():
        for person, names in role_names.items():
            st, b = api(base, admin_key, "POST", f"/projects/{project['id']}/memberships.json", {"membership": {
                "user_id": people[person]["id"], "role_ids": [role_id[n] for n in names],
            }})
            must(st, b, f"membership {person} in {project['identifier']}")

    web = projects["web-store"]
    mobile = projects["mobile-app"]

    versions = {}
    for name, status, due, description in (
        ("Release 2.0", "open", day(14), "Checkout, cart, and order reliability work for the next web store release."),
        ("Release 1.9", "closed", day(-35), "Previous web store release, kept for history."),
    ):
        st, b = api(base, admin_key, "POST", f"/projects/{web['id']}/versions.json", {"version": {
            "name": name, "status": status, "due_date": due, "description": description,
        }})
        versions[name] = must(st, b, f"version {name}")["version"]

    categories = {}
    for name in ("API", "Frontend", "Auth", "Infra"):
        st, b = api(base, admin_key, "POST", f"/projects/{web['id']}/issue_categories.json", {
            "issue_category": {"name": name}
        })
        categories[name] = must(st, b, f"category {name}")["issue_category"]

    def person_key(person):
        return people[person]["api_key"]

    def add_issue(project, spec):
        fields = {
            "project_id": project["id"],
            "tracker_id": tracker_id[spec.get("tracker", "Feature")],
            "subject": spec["subject"],
            "description": spec.get("description", ""),
            "priority_id": priority_id[spec.get("priority", "Normal")],
        }
        if spec.get("assignee"):
            fields["assigned_to_id"] = people[spec["assignee"]]["id"]
        if spec.get("start") is not None:
            fields["start_date"] = spec["start"]
        if spec.get("due") is not None:
            fields["due_date"] = spec["due"]
        if spec.get("done") is not None:
            fields["done_ratio"] = spec["done"]
        if spec.get("category"):
            fields["category_id"] = categories[spec["category"]]["id"]
        if spec.get("version"):
            fields["fixed_version_id"] = versions[spec["version"]]["id"]
        if spec.get("parent"):
            fields["parent_issue_id"] = spec["parent"]
        author = spec.get("author", "alex")
        st, b = api(base, person_key(author), "POST", "/issues.json", {"issue": fields})
        issue = must(st, b, f"issue {spec['subject']}")["issue"]
        target_status = spec.get("status", "New")
        update = {}
        if target_status != "New":
            update["status_id"] = status_id[target_status]
        if spec.get("done") is not None:
            update["done_ratio"] = spec["done"]
        if update:
            st, b = api(base, admin_key, "PUT", f"/issues/{issue['id']}.json", {"issue": update})
            must(st, b, f"status for {spec['subject']}")
        return issue["id"]

    def add_note(issue, person, text):
        st, b = api(base, person_key(person), "PUT", f"/issues/{issue}.json", {"issue": {"notes": text}})
        must(st, b, f"note by {person} on issue {issue}")

    ids = {}

    def put(key, project, spec):
        ids[key] = add_issue(project, spec)
        return ids[key]

    release_desc = """## Release 2.0 scope

Finish the checkout and cart work, tighten authentication, and close the order-data migration before the release window.

This parent issue is the plan of record for the demo WBS tree."""

    put("release_parent", web, {
        "subject": "Release 2.0", "tracker": "Feature", "status": "In Progress",
        "priority": "High", "assignee": "alex", "author": "alex",
        "start": day(-21), "due": day(14), "done": 35,
        "category": "Infra", "version": "Release 2.0", "description": release_desc,
    })

    put("backend_api", web, {
        "subject": "Backend API: checkout endpoints", "tracker": "Feature", "status": "Closed",
        "priority": "High", "assignee": "priya", "author": "alex",
        "start": day(-21), "due": day(-7), "done": 100,
        "category": "API", "version": "Release 2.0", "parent": ids["release_parent"],
        "description": "Implement the cart validation, totals, and checkout confirmation endpoints needed by the new cart page.",
    })
    put("sso_login", web, {
        "subject": "Authentication: SSO login", "tracker": "Feature", "status": "In Progress",
        "priority": "High", "assignee": "alex", "author": "alex",
        "start": day(-9), "due": day(10), "done": 50,
        "category": "Auth", "version": "Release 2.0", "parent": ids["release_parent"],
        "description": "Add single sign-on for staff accounts while keeping password login as a fallback.",
    })
    put("frontend_cart", web, {
        "subject": "Frontend: new cart page", "tracker": "Feature", "status": "In Progress",
        "priority": "High", "assignee": "alex", "author": "alex",
        "start": day(-21), "due": day(14), "done": 20,
        "category": "Frontend", "version": "Release 2.0", "parent": ids["release_parent"],
        "description": "Replace the cart with the new responsive page and wire it to the checkout endpoints.",
    })
    put("cart_layout", web, {
        "subject": "Cart page layout and responsive states", "tracker": "Feature", "status": "In Progress",
        "priority": "Normal", "assignee": "priya", "author": "alex",
        "start": day(-21), "due": day(7), "done": 30,
        "category": "Frontend", "version": "Release 2.0", "parent": ids["frontend_cart"],
        "description": "Build the desktop and mobile layouts, empty state, error state, and loading skeletons.",
    })
    put("cart_api_wiring", web, {
        "subject": "Cart API wiring and checkout handoff", "tracker": "Feature", "status": "In Progress",
        "priority": "Normal", "assignee": "alex", "author": "alex",
        "start": day(-14), "due": day(14), "done": 10,
        "category": "Frontend", "version": "Release 2.0", "parent": ids["frontend_cart"],
        "description": "Connect the new cart page to totals, inventory validation, and checkout confirmation.",
    })
    put("db_migration", web, {
        "subject": "Database migration for orders", "tracker": "Feature", "status": "In Progress",
        "priority": "High", "assignee": "ken", "author": "alex",
        "start": day(-18), "due": day(-3), "done": 60,
        "category": "Infra", "version": "Release 2.0", "parent": ids["release_parent"],
        "description": "Move order line totals and tax snapshots into the new order schema without downtime.",
    })
    put("integration_suite", web, {
        "subject": "Integration test suite", "tracker": "Feature", "status": "New",
        "priority": "Normal", "assignee": "maria", "author": "alex",
        "start": day(5), "due": day(12), "done": 0,
        "category": "Infra", "version": "Release 2.0", "parent": ids["release_parent"],
        "description": "Add browser-level checkout, login, and order-history tests for the release candidate.",
    })

    timeout_desc = f"""## Summary

The checkout API starts timing out when the evening load test reaches roughly 120 concurrent shoppers.

## Steps to reproduce

1. Seed a test shop with 500 open carts.
2. Run the standard checkout load profile for ten minutes.
3. Watch `POST /checkout/confirm` during the last three minutes.

## What I see

```text
{day(-2)} 21:13:58 INFO  checkout workers=8 active_users=118
{day(-2)} 21:14:02 WARN  db connection wait exceeded 3000 ms
{day(-2)} 21:14:03 ERROR POST /checkout/confirm timed out after 5000 ms
{day(-2)} 21:14:04 ERROR POST /checkout/confirm timed out after 5000 ms
{day(-2)} 21:14:05 INFO  pool_size=5 checked_out=5 waiting=11
```

## Hypothesis

The database connection pool is probably exhausted. Checkout holds a connection while inventory and payment calls finish, so a small pool can block every worker under load."""

    put("bug_timeout", web, {
        "subject": "API timeout on checkout under load", "tracker": "Bug", "status": "In Progress",
        "priority": "Immediate", "assignee": "alex", "author": "maria",
        "start": day(-6), "due": day(-2), "done": 40,
        "category": "API", "description": timeout_desc,
    })
    put("bug_password_reset", web, {
        "subject": "Authentication error after password reset", "tracker": "Bug", "status": "New",
        "priority": "High", "assignee": "alex", "author": "maria",
        "start": day(-4), "due": day(-1), "done": 0,
        "category": "Auth",
        "description": "After a successful password reset, the first login sometimes returns `invalid token` until the user waits a minute or signs in a second time.",
    })
    put("bug_webhook", web, {
        "subject": "Payment webhook retries fail", "tracker": "Bug", "status": "Feedback",
        "priority": "Normal", "assignee": "alex", "author": "maria",
        "start": day(-9), "due": day(-4), "done": 50,
        "category": "API",
        "description": "Webhook retries from the payment provider fail with a 409 when the original delivery was already processed. The provider expects a 2xx for duplicate deliveries.",
    })

    put("incident_spring_sale", web, {
        "subject": "Checkout API timeouts during the spring sale", "tracker": "Bug", "status": "Closed",
        "priority": "Urgent", "assignee": "priya", "author": "maria",
        "start": day(-128), "due": day(-121), "done": 100,
        "category": "API",
        "description": "During the spring sale the checkout API timed out in bursts. The first suspicion was payment provider latency, but the timeouts continued after provider latency recovered.",
    })
    put("incident_order_slow", web, {
        "subject": "Order API slow responses after deploy", "tracker": "Bug", "status": "Closed",
        "priority": "High", "assignee": "priya", "author": "ken",
        "start": day(-95), "due": day(-88), "done": 100,
        "category": "API",
        "description": "Order detail API responses became slow immediately after a deploy, especially for orders with many lines. A checkout timeout alarm fired at the same time, which made the deploy look like a connection problem.",
    })
    put("incident_payment_provider", web, {
        "subject": "Timeout calling payment provider", "tracker": "Bug", "status": "Rejected",
        "priority": "Normal", "assignee": "ken", "author": "maria",
        "start": day(-75), "due": day(-70), "done": 100,
        "category": "API",
        "description": "A small number of checkout API calls to the payment provider hit a timeout under load in the sandbox environment, so the first concern was a connection problem.",
    })

    add_note(ids["incident_spring_sale"], "maria",
             "I pulled the sale-window metrics: checkout p95 rose from 420 ms to more than 5 seconds while cart and product pages stayed normal.")
    add_note(ids["incident_spring_sale"], "priya",
             "Reproduced in staging. The checkout worker holds a database connection while it waits for inventory, so the pool empties as soon as traffic spikes.")
    add_note(ids["incident_spring_sale"], "ken",
             "Root cause: the DB connection pool was exhausted. We fixed it by raising the pool size from 5 to 20 and adding a 2 second timeout plus one retry. Checkout p95 is back under 400 ms.")
    add_note(ids["incident_order_slow"], "priya",
             "The slow requests began right after the deploy and only affected order detail pages with many order lines.")
    add_note(ids["incident_order_slow"], "ken",
             "Found an N+1 query in order lines. Fixed by eager loading order lines and confirmed that the query count is flat in the performance test.")
    add_note(ids["incident_payment_provider"], "ken",
             "This was a sandbox certificate problem rather than an application timeout. No production impact; rejecting this report.")

    add_note(ids["bug_timeout"], "maria",
             "I reran the load profile this morning. The first timeout appears as soon as the connection wait line shows up, which supports the pool hypothesis.")
    add_note(ids["bug_timeout"], "ken",
             "The database itself is not saturated. Connections are idle in the application pool while other requests wait, so I agree this is a pool sizing and checkout hold-time problem.")
    add_note(ids["bug_timeout"], "alex",
             "I am comparing this with the spring sale incident before changing the pool. Next step: reproduce with the checkout-only workload and capture pool metrics.")
    add_note(ids["bug_password_reset"], "maria",
             "Reproduction is consistent in the smoke environment: reset the password, sign in within ten seconds, and the first token exchange fails.")
    add_note(ids["bug_password_reset"], "priya",
             "The reset job may write the token to the replica before replication catches up. I would check whether login reads and writes use different database roles.")
    add_note(ids["bug_webhook"], "maria",
             "The provider console shows three retries for every duplicate delivery. Their documentation says duplicate webhook ids should return success once processed.")
    add_note(ids["bug_webhook"], "alex",
             "I asked for one concrete webhook id and payload signature in the provider ticket. Until then I am keeping this in feedback rather than guessing.")

    simple_descs = {
        "bulk_export": "Let support and operations export filtered orders to CSV for reconciliation. Large exports should finish in the background.",
        "backoffice_filters": "Add saved filters for status, payment state, fulfillment state, and date range in the backoffice order list.",
        "slow_export": "Exports with more than ten thousand rows sometimes take several minutes and appear stuck even when they eventually finish.",
        "coupon_case": "A lowercase coupon code is rejected even when the same uppercase code is active.",
        "password_logo": "The reset-password email still uses the old storefront logo.",
        "invoice_pdf": "Customers need a stable PDF invoice download from the order confirmation page and order history.",
        "billing_address": "A customer reports that changing the billing address keeps the old address on the next invoice.",
        "vat_rounding": "Support needs a confirmed explanation for cent-level VAT rounding differences on invoices.",
        "redis_upgrade": "Move web sessions to the new Redis cluster before the traffic increase expected next month.",
        "webhook_retention": "Define and implement a retention policy for webhook delivery logs so debugging data is kept without unbounded growth.",
        "search_suggestions": "Show product-name suggestions while the shopper types in storefront search.",
        "cart_badge": "The cart badge sometimes keeps the previous count after logout until the page is refreshed.",
        "print_styles": "The order confirmation page loses spacing and hides totals when printed.",
        "gift_message": "Email receipts do not include the gift message even though it appears on the order confirmation page.",
        "customer_import": "Support wants a safe way to import a customer list from a spreadsheet for a migration.",
        "rate_limit_reset": "Rate-limit password reset attempts per account and per network block.",
        "sales_widget": "Show weekly sales, order count, and conversion on the admin dashboard.",
        "help_articles": "Update the checkout help articles for the new payment flow.",
        "inventory_sync": "Inventory sync occasionally leaves a reservation after the order is cancelled.",
        "keyboard_shortcuts": "Add keyboard shortcuts for moving through the admin order list and opening the selected order.",
        "warehouse_cutoff": "A customer asked why the warehouse cutoff time differs between two delivery regions.",
        "retina_icons": "Payment method icons look blurry on high-density screens.",
        "export_audit": "Keep an audit trail of who exported order data, which filter was used, and when the export finished.",
    }

    extra_specs = [
        ("bulk_export", "Bulk export orders to CSV", "Feature", "New", "Normal", "alex", "alex", None, None, 0, "API", "Release 2.0"),
        ("backoffice_filters", "Backoffice order search filters", "Feature", "In Progress", "Normal", "priya", "alex", -6, 9, 40, "Frontend", "Release 2.0"),
        ("slow_export", "Slow order export for large accounts", "Bug", "Feedback", "High", "alex", "maria", -11, 2, 70, "API", None),
        ("coupon_case", "Coupon code is case sensitive", "Bug", "New", "Low", "maria", "maria", None, None, 0, "Frontend", None),
        ("password_logo", "Reset password email uses the old logo", "Bug", "Resolved", "Low", "ken", "maria", None, None, 100, "Auth", None),
        ("invoice_pdf", "Add invoice PDF download", "Feature", "In Progress", "Normal", "alex", "alex", -4, 16, 30, "API", "Release 2.0"),
        ("billing_address", "Support: customer cannot change billing address", "Support", "New", "High", "alex", "maria", None, None, 0, "Frontend", None),
        ("vat_rounding", "Support: VAT rounding question for invoices", "Support", "Feedback", "Normal", "maria", "maria", None, None, 30, "Infra", None),
        ("redis_upgrade", "Upgrade Redis for session storage", "Feature", "In Progress", "Normal", "ken", "alex", -15, 8, 60, "Infra", None),
        ("webhook_retention", "Log retention policy for webhook deliveries", "Feature", "New", "Low", None, "alex", None, None, 0, "Infra", None),
        ("search_suggestions", "Search suggestions for product names", "Feature", "In Progress", "Normal", "alex", "alex", -2, 12, 10, "Frontend", "Release 2.0"),
        ("cart_badge", "Cart badge count is stale after logout", "Bug", "New", "Low", "priya", "maria", None, None, 0, "Frontend", None),
        ("print_styles", "Order confirmation page missing print styles", "Bug", "Resolved", "Low", "alex", "maria", None, None, 100, "Frontend", None),
        ("gift_message", "Email receipts omit gift message", "Bug", "In Progress", "Normal", "alex", "maria", -5, 4, 50, "API", None),
        ("customer_import", "Support: import customer list from spreadsheet", "Support", "New", "Normal", "maria", "maria", None, None, 0, "Infra", None),
        ("rate_limit_reset", "Rate limit password reset attempts", "Feature", "In Progress", "High", "ken", "alex", -7, 5, 55, "Auth", "Release 2.0"),
        ("sales_widget", "Admin dashboard weekly sales widget", "Feature", "Closed", "Normal", "priya", "alex", -40, -20, 100, "Frontend", None),
        ("help_articles", "Support: update checkout help articles", "Support", "Closed", "Low", "maria", "maria", None, None, 100, "Infra", None),
        ("inventory_sync", "Inventory sync leaves stale reservations", "Bug", "In Progress", "High", "alex", "ken", -3, 6, 45, "API", None),
        ("keyboard_shortcuts", "Keyboard shortcuts for the admin order list", "Feature", "New", "Low", "priya", "alex", None, None, 0, "Frontend", None),
        ("warehouse_cutoff", "Support: question about warehouse cutoff times", "Support", "Feedback", "Low", "alex", "maria", None, None, 20, "Infra", None),
        ("retina_icons", "Payment method icons look blurry on retina screens", "Bug", "Resolved", "Low", "ken", "maria", None, None, 100, "Frontend", None),
        ("export_audit", "Audit trail for order export", "Feature", "New", "Normal", "alex", "alex", None, None, 0, "Infra", "Release 2.0"),
    ]
    for key, subject, tracker, status, priority, assignee, author, start_off, due_off, done, category, version in extra_specs:
        put(key, web, {
            "subject": subject, "tracker": tracker, "status": status, "priority": priority,
            "assignee": assignee, "author": author,
            "start": day(start_off) if start_off is not None else None,
            "due": day(due_off) if due_off is not None else None,
            "done": done, "category": category, "version": version,
            "description": simple_descs[key],
        })

    extra_notes = {
        "bulk_export": [
            ("maria", "For reconciliation we need order number, order date, payment state, tax total, and currency in the first export."),
            ("alex", "I agree. I am keeping the first version small, but the audit trail needs to be designed before this ships."),
        ],
        "backoffice_filters": [
            ("priya", "The filter model is in place. I am still tuning the date-range control before asking for review."),
            ("ken", "Please add an index for the fulfillment-state filter; the current query plan scans too many rows on large accounts."),
        ],
        "slow_export": [
            ("maria", "I can reproduce this with the large demo account. The progress indicator stays at zero for about two minutes."),
            ("alex", "Let us separate the UI progress problem from the query problem before estimating a fix."),
        ],
        "coupon_case": [
            ("maria", "Example: the active coupon is valid in uppercase but the lowercase checkout form rejects it."),
        ],
        "password_logo": [
            ("ken", "The mailer template now uses the current logo asset. I marked this resolved after checking both plaintext and HTML mail."),
        ],
        "invoice_pdf": [
            ("alex", "Scope for the first pass: one template, no credit notes, and the same tax snapshot as the web invoice."),
            ("priya", "Please keep the PDF filename stable; support links to it from several help articles."),
        ],
        "billing_address": [
            ("maria", "The customer changes the address in checkout, but the next invoice still renders the old billing snapshot."),
        ],
        "vat_rounding": [
            ("maria", "Support is waiting for a short explanation they can paste into the customer reply."),
        ],
        "inventory_sync": [
            ("alex", "I found one stale reservation from a cancelled order. I am checking whether cancellation and sync are using the same transaction boundary."),
        ],
        "rate_limit_reset": [
            ("ken", "The first implementation is behind a feature flag. I am testing lockout behavior with the QA account before enabling it broadly."),
        ],
    }
    for key, notes in extra_notes.items():
        for person, text in notes:
            add_note(ids[key], person, text)

    def add_relation(from_key, to_key, relation_type):
        st, b = api(base, admin_key, "POST", f"/issues/{ids[from_key]}/relations.json", {
            "relation": {"issue_to_id": ids[to_key], "relation_type": relation_type}
        })
        must(st, b, f"relation {from_key} {relation_type} {to_key}")

    add_relation("bulk_export", "export_audit", "relates")
    add_relation("slow_export", "bulk_export", "blocks")
    add_relation("rate_limit_reset", "bug_password_reset", "relates")
    add_relation("search_suggestions", "cart_badge", "relates")

    put("mobile_parent", mobile, {
        "subject": "Mobile release 1.4 polish", "tracker": "Feature", "status": "In Progress",
        "priority": "High", "assignee": "alex", "author": "alex",
        "start": day(-10), "due": day(10), "done": 40,
        "description": "Small release focused on offline cart behavior, push preferences, and checkout polish.",
    })
    put("mobile_offline_cart", mobile, {
        "subject": "Android: offline cart cache", "tracker": "Feature", "status": "In Progress",
        "priority": "Normal", "assignee": "ken", "author": "alex",
        "start": day(-10), "due": day(10), "done": 50,
        "parent": ids["mobile_parent"],
        "description": "Keep the last cart available offline and sync quantity changes when the network returns.",
    })
    put("mobile_push_prefs", mobile, {
        "subject": "iOS: push notification preferences", "tracker": "Feature", "status": "Resolved",
        "priority": "Normal", "assignee": "priya", "author": "alex",
        "start": day(-8), "due": day(6), "done": 90,
        "parent": ids["mobile_parent"],
        "description": "Let shoppers choose order updates, promotions, and back-in-stock pushes independently.",
    })
    put("mobile_crash", mobile, {
        "subject": "Crash when scanning a loyalty card", "tracker": "Bug", "status": "In Progress",
        "priority": "Immediate", "assignee": "alex", "author": "maria",
        "start": day(-5), "due": day(-1), "done": 30,
        "description": "The Android build crashes after the camera opens for a loyalty-card scan on several devices.",
    })
    put("mobile_scanner_rotation", mobile, {
        "subject": "Barcode scanner preview is upside down", "tracker": "Bug", "status": "Resolved",
        "priority": "High", "assignee": "ken", "author": "maria",
        "done": 100,
        "description": "The scanner preview rotates incorrectly on one tablet model in landscape mode.",
    })
    put("mobile_biometric", mobile, {
        "subject": "Add biometric unlock", "tracker": "Feature", "status": "New",
        "priority": "Normal", "assignee": "alex", "author": "alex",
        "description": "Offer biometric unlock for returning shoppers while keeping the account PIN as a fallback.",
    })
    put("mobile_duplicate_push", mobile, {
        "subject": "Order tracking push arrives twice", "tracker": "Bug", "status": "Feedback",
        "priority": "Normal", "assignee": "alex", "author": "maria",
        "start": day(-4), "due": day(3), "done": 40,
        "description": "Some order tracking pushes arrive twice when the carrier sends both a depot scan and an out-for-delivery scan close together.",
    })
    put("mobile_migrate_account", mobile, {
        "subject": "Support: how to migrate an account to a new phone",
        "tracker": "Support", "status": "New", "priority": "Normal", "assignee": "maria", "author": "maria",
        "description": "Write the support answer for moving an account, saved carts, and notification settings to a new phone.",
    })
    put("mobile_dark_mode", mobile, {
        "subject": "Dark mode contrast on the checkout button", "tracker": "Bug", "status": "New",
        "priority": "Low", "assignee": "priya", "author": "maria",
        "description": "The checkout button text does not have enough contrast in dark mode on small screens.",
    })
    put("mobile_release_notes", mobile, {
        "subject": "Prepare release notes for version 1.4", "tracker": "Support", "status": "In Progress",
        "priority": "Normal", "assignee": "alex", "author": "alex",
        "start": day(-1), "due": day(7), "done": 20,
        "description": "Draft short release notes covering offline carts, push preferences, and scanner fixes.",
    })

    add_note(ids["mobile_crash"], "maria",
             "I can reproduce this on two Android devices: open loyalty card scan, grant camera permission, then rotate the phone once.")
    add_note(ids["mobile_crash"], "alex",
             "This is now the top mobile issue. I am checking whether the camera lifecycle owner is recreated before the scan result listener is attached.")
    add_note(ids["mobile_offline_cart"], "ken",
             "The cache merge is working for quantity changes. I still need to resolve what happens when a cached item is removed from the catalog.")
    add_note(ids["mobile_duplicate_push"], "maria",
             "The duplicate pair has the same order id but different carrier scan types. I attached examples to the support ticket.")
    add_note(ids["mobile_release_notes"], "alex",
             "First draft is started. I will keep the scanner fix vague until support confirms which devices are affected.")

    web_count = len([k for k in ids if not k.startswith("mobile_")])
    mobile_count = len([k for k in ids if k.startswith("mobile_")])
    env = {
        "base": base,
        "admin_key": admin_key,
        "users": {
            person["login"]: {"id": person["id"], "api_key": person["api_key"]}
            for person in people.values()
        },
        "projects": [
            {"id": web["id"], "identifier": web["identifier"], "name": web["name"]},
            {"id": mobile["id"], "identifier": mobile["identifier"], "name": mobile["name"]},
        ],
        "demo": {
            "today": today.isoformat(),
            "release_parent_id": ids["release_parent"],
            "release_children": [
                ids["backend_api"], ids["sso_login"], ids["frontend_cart"],
                ids["db_migration"], ids["integration_suite"],
            ],
            "overdue_bug_ids": [ids["bug_timeout"], ids["bug_password_reset"], ids["bug_webhook"]],
            "past_incident_ids": [ids["incident_spring_sale"], ids["incident_order_slow"], ids["incident_payment_provider"]],
            "mobile_parent_id": ids["mobile_parent"],
        },
    }
    fd = os.open(args.out_env_json, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(env, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"done: web-store {web_count} issues, mobile-app {mobile_count} issues -> {args.out_env_json}")


if __name__ == "__main__":
    main()
