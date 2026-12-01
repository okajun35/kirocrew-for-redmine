# Design — Redmine Board

This is a concise English design summary. It does not copy the detailed Japanese design documents; read these for authoritative details:

- [docs/SPEC.md](../../../docs/SPEC.md)
- [docs/SPEC-search-board.md](../../../docs/SPEC-search-board.md)
- [docs/SPEC-local-index.md](../../../docs/SPEC-local-index.md)
- [docs/SPEC-wbs.md](../../../docs/SPEC-wbs.md)
- [docs/VERIFICATION.md](../../../docs/VERIFICATION.md)

## Architecture overview

```text
Kiro Crew
└── Redmine Board external app
    ├── React UI (ui/src, bundled as ui/dist/index.mjs)
    │   ├── Settings / sync project selection
    │   ├── Search and filters
    │   ├── List / Kanban / WBS / Issue detail
    │   ├── Draft handoff to bundled agent
    │   └── Embedded board chat
    ├── Python backend hook (backend/)
    │   ├── HTTP routes for the UI
    │   ├── owner-only write routes
    │   └── background synchronization thread
    ├── stdio MCP server (mcp/server.py)
    │   ├── read-only Redmine and local-copy tools
    │   ├── current-screen and WBS summary tools
    │   ├── page display control
    │   └── approval-gated Redmine write tools
    ├── shared core (rb_core/)
    │   ├── Redmine REST client
    │   ├── settings and credential storage
    │   ├── query parser and SQL compiler
    │   ├── SQLite + FTS5 local index
    │   ├── synchronization and WBS rollups
    │   └── current-page / show-request state files
    └── bundled agent + skill
```

External systems:

- Redmine is the authoritative store for issues, users, permissions, statuses and workflow.
- Kiro Crew provides the app host, UI SDK, chat, agent runtime and MCP tool approval flow.

## Main data flows

### Settings and connection test

1. The UI sends base URL and API key input to the backend settings routes.
2. The backend validates input and tests `/users/current.json` over REST.
3. Settings are written atomically to the app data directory with mode `0600`.
4. The response contains whether a key is configured, never the key itself.

### Synchronization

1. The owner selects sync-root projects in Settings.
2. A backend thread reads those projects and subprojects through REST.
3. Issue rows, comments and FTS rows are written to `data/index.sqlite3` under a single-writer lock.
4. Incremental sync uses `updated_on >= <last seen>` and runs every 15 minutes while the backend is running.
5. A daily full check rereads issue ids for each root and deletes copied rows that Redmine no longer returns.
6. The UI reads sync status and can request `sync now`.

### Search, list, board and WBS reads

1. UI list controls and the advanced expression box maintain one query expression.
2. Backend routes parse that expression with `rb_core/query.py`.
3. `rb_core/index.py` compiles it to SQL over the local copy.
4. List, board, tab counts, similar issues and WBS use the local copy.
5. Metadata such as statuses, projects, trackers, members, versions, categories and custom fields still comes from REST.

### Detail and writes

1. Detail reads use REST with `journals,attachments,relations,children,allowed_statuses`.
2. The backend refreshes the local copy best-effort after detail reads.
3. UI writes and MCP writes use REST, then re-read the issue to confirm the result because Redmine can silently ignore some invalid changes.
4. The backend write routes are owner-only and reject app tokens.
5. MCP write tools are not auto-approved by the bundled agent.

### Agent awareness of the open page

1. When the UI loads list, board or WBS data, it passes `current=1` and the backend records the visible tab/query/options in app data.
2. `redmine_board_current` reads that record and summarizes the same data for the agent.
3. When the agent calls `redmine_board_show`, it writes a validated show request to app data.
4. The open UI polls `/show` and switches its displayed query/tab/columns. This changes only the page display; it does not write to Redmine.

## Local data stores

| Store | Purpose | Protection |
|---|---|---|
| `data/settings.json` | base URL, API key, UI/backend settings, sync roots | mode `0600`; key never returned |
| `data/views.json` | saved views | mode `0600` |
| `data/index.sqlite3` | copied issues, comments, FTS5 index, sync state | mode `0600`, WAL, single-writer lock |
| `data/index.lock` | single-writer synchronization lock | mode `0600` |
| `data/current-view.json` | current open page state for `redmine_board_current` | app data directory |
| `data/show-request.json` | latest agent display request for the open page | app data directory |

The security boundary is that all runtime state stays in the app data directory.

## Query model

The shared expression uses `field:value` tokens and bare keywords:

```text
assignee:me status:"In Progress" updated:<7d login -CSV
```

- Fields AND together.
- Comma-separated values in one field OR together.
- Leading `-` negates.
- Bare words are keyword terms.
- `#123` opens one issue directly.
- Date fields accept documented relative and absolute forms.
- The UI dropdowns rewrite this expression, so the UI, saved views and MCP tools share one representation.

The full grammar and verified REST behavior are in `docs/SPEC-search-board.md` and `docs/VERIFICATION.md`.

## WBS design

WBS rows come from the same query but include closed issues unless a status filter says otherwise. The builder:

1. Selects matching issues.
2. Adds ancestors and descendants available in the local copy.
3. Builds parent/child trees and optional groups.
4. Rolls leaf progress, dates and counts upward.
5. Assigns five-level schedule health in this order: done, planned, overdue, behind, on track.
6. Uses the worst child health for parents and groups.

Detailed rules are in `docs/SPEC-wbs.md` section 3.1.

## MCP design

`mcp/server.py` implements newline-delimited JSON-RPC 2.0 directly with the Python standard library because Kiro Crew starts it with a bare `python3`. It is stateless: each tool call reads current settings and opens the SQLite copy read-only where needed.

| Tool | Redmine write? | Bundled-agent approval behavior |
|---|---:|---|
| `redmine_search` | no | auto-approved |
| `redmine_similar_issues` | no | auto-approved |
| `redmine_board_current` | no | auto-approved |
| `redmine_wbs` | no | auto-approved |
| `redmine_get_issue` | no | auto-approved |
| `redmine_list_statuses` | no | auto-approved |
| `redmine_list_projects` | no | auto-approved |
| `redmine_board_show` | no — display only | auto-approved |
| `redmine_add_comment` | yes | approval required |
| `redmine_update_status` | yes | approval required |

## Security design

- Pin all REST traffic to the configured base URL; never follow redirects.
- Scrub the API key from errors before returning them.
- Keep user-authored Redmine text under `untrusted_content` in MCP responses.
- Render Markdown through the host's sanitizing renderer.
- Fail closed when owner gating is unavailable in the host.
- Do not auto-approve agent writes.
- Use the user's own API key; do not use Redmine administrator impersonation.

See `docs/SPEC.md` section 7 for the full non-functional security requirements.

## Verification facts

Verified against Redmine 5.1.12 and 6.1.6 unless noted otherwise:

- `any_searchable=~` searches subject, description and comments and can combine with other filters.
- `issues.json` defaults to open issues unless `status_id=*` is sent.
- `include=allowed_statuses` returns user-specific allowed transitions.
- Some invalid writes return `204` without applying the field change, so writes are re-read for confirmation.
- REST API disabled returns 403 for authenticated endpoints; invalid keys return 401.
- `limit` is clamped to 100.
- `subproject_id=*` includes subprojects regardless of the Redmine display setting.
- Adding a comment advances `updated_on`, so incremental sync can notice comment changes.

The exact commands and responses are recorded in `docs/VERIFICATION.md`.
