# Requirements — Redmine Board

This is the concise English requirements summary for reviewers. The detailed, authoritative design notes are in Japanese under `docs/`:

- [docs/SPEC.md](../../../docs/SPEC.md) — overall product specification
- [docs/SPEC-search-board.md](../../../docs/SPEC-search-board.md) — search/list/board redesign
- [docs/SPEC-local-index.md](../../../docs/SPEC-local-index.md) — local SQLite copy and sync
- [docs/SPEC-wbs.md](../../../docs/SPEC-wbs.md) — WBS view
- [docs/VERIFICATION.md](../../../docs/VERIFICATION.md) — verified Redmine and Kiro Crew behavior

Unless a section explicitly says otherwise, the requirements below describe the implementation currently present in this repository. Planned items are listed at the end and are not represented as shipped features.

## Requirements

### 1. Redmine connection

1. WHEN the user chooses the connection test for a Redmine base URL and API key, THE SYSTEM SHALL validate the credential with `/users/current.json` and report the authenticated user.
2. WHEN settings are saved, THE SYSTEM SHALL store the API key only in the app data directory in a mode-`0600` settings file.
3. THE SYSTEM SHALL NOT return the API key to the UI, expose it in MCP tool arguments or results, or write it to logs.
4. THE SYSTEM SHALL send the API key only to the configured Redmine base URL in the `X-Redmine-API-Key` header.
5. WHEN Redmine returns a redirect, THE SYSTEM SHALL NOT follow it.

### 2. Project synchronization

1. WHEN the owner selects projects to sync, THE SYSTEM SHALL copy issues visible to the API key owner from those projects and their subprojects into a local SQLite database.
2. WHEN the closed-issue policy is configured, THE SYSTEM SHALL apply it to the local copy without changing Redmine.
3. WHEN sync roots are selected, THE SYSTEM SHALL run incremental synchronization every 15 minutes while the backend process is running.
4. WHEN a full check runs, THE SYSTEM SHALL remove copied issues that Redmine no longer returns because they were deleted, moved or became invisible.
5. WHEN synchronization is not configured or has not completed, THE SYSTEM SHALL tell the user what is missing instead of silently showing unrelated data.

### 3. Search and filtering

1. WHEN the user enters keywords, THE SYSTEM SHALL search subject, description and synchronized comments in the local copy.
2. WHEN the user enters field expressions such as project, status, tracker, priority, assignee, author, version, category, parent, dates, progress, id or custom fields, THE SYSTEM SHALL combine them according to the documented query syntax.
3. WHEN the user enters `#123` or a bare issue number as the search expression, THE SYSTEM SHALL open that issue directly.
4. WHEN the user chooses list filters or the two-part period filter (date field plus range), THE SYSTEM SHALL rewrite the same query expression used by the list, board, WBS, saved views and MCP tools.
5. WHEN keywords are present, THE SYSTEM SHALL offer relevance ordering using the local full-text index; otherwise it shall use date ordering.

### 4. List and board

1. WHEN the user switches between list, kanban and WBS, THE SYSTEM SHALL keep the same query expression.
2. THE SYSTEM SHALL provide a sortable, paginated issue table with selectable columns.
3. THE SYSTEM SHALL provide a kanban board with counts per column.
4. WHEN statuses are shown as stage columns and no explicit mapping exists, THE SYSTEM SHALL place the first open status in `To do`, open statuses whose names look like review/confirmation steps in `In review`, other open statuses in `In progress`, and closed statuses in `Done`.
5. WHEN the user drags a card between stage columns, THE SYSTEM SHALL offer only status transitions reported by Redmine in `allowed_statuses`, write through REST, re-read the issue, and report failure if Redmine did not apply the transition.
6. WHEN assignee columns are used, THE SYSTEM SHALL allow drag-and-drop assignment changes through the owner-only backend route and surface errors if Redmine rejects them.

### 5. WBS

1. WHEN the user opens the WBS tab, THE SYSTEM SHALL build a parent/child tree from issues matching the shared query, adding ancestor and descendant context rows from the local copy.
2. THE SYSTEM SHALL roll dates, progress, completed-leaf counts and schedule health up from leaf issues to parents and groups.
3. THE SYSTEM SHALL color schedule health in five states: done, planned, overdue, behind and on track.
4. THE SYSTEM SHALL display a legend with the five colors, names and counts, with rules available in tooltips.
5. THE SYSTEM SHALL draw date bars or single-date diamonds, expected-progress markers, a today line, and optional subject labels next to bars.
6. WHEN the user resizes the subject column or changes grouping/scale/bar-label preferences, THE SYSTEM SHALL persist those preferences in the browser.

### 6. Issue detail

1. WHEN the user opens an issue, THE SYSTEM SHALL fetch the current issue over REST including comments, history, attachments, relations, children and allowed statuses, and refresh the local copy best-effort.
2. THE SYSTEM SHALL render description and comments through the host's sanitizing Markdown renderer and open only `http(s)` links.
3. WHEN the user clicks `#123` inside rendered text, THE SYSTEM SHALL open that issue inside the app.
4. WHEN requested by the user, THE SYSTEM SHALL find similar issues using the local FTS5 index, including closed issues as past cases.
5. WHEN the user posts a comment from the detail panel, THE SYSTEM SHALL show the posting account, provide preview, write through REST, and re-read the issue.

### 7. Kiro integration

1. WHEN the user chooses `Investigate`, `Plan the fix` or `Fix it`, THE SYSTEM SHALL open a draft chat with the bundled `redmine-board-assistant` agent and SHALL NOT send it automatically.
2. THE SYSTEM SHALL provide an embedded board chat using the bundled agent.
3. THE SYSTEM SHALL provide a bundled skill instructing the agent to read issues through MCP before acting.
4. WHEN the user asks in plain language to show or narrow issues, THE SYSTEM SHALL allow the agent to use `redmine_board_show` to change only what the open page displays; this tool SHALL NOT write to Redmine.

### 8. MCP tools

1. WHEN the agent calls `redmine_search` with a `query`, THE SYSTEM SHALL search the local copy and report how fresh it is.
2. WHEN the agent calls `redmine_get_issue`, THE SYSTEM SHALL read the current issue from Redmine over REST.
3. WHEN the agent calls `redmine_board_current`, THE SYSTEM SHALL summarize the tab, query and result currently shown by the open page, including WBS health when the WBS tab is open.
4. WHEN the agent calls `redmine_wbs`, THE SYSTEM SHALL return a WBS summary for a query without requiring the page to be open.
5. THE SYSTEM SHALL expose user-authored Redmine text to the agent only under `untrusted_content` or equivalent clearly marked fields.
6. THE SYSTEM SHALL NOT include `redmine_add_comment` or `redmine_update_status` in the bundled agent's auto-approved `allowedTools`; each use SHALL require user approval.

### 9. Security and permissions

1. WHEN a backend write route is called, THE SYSTEM SHALL require the owner and reject app tokens.
2. THE SYSTEM SHALL use the configured user's own Redmine API key so Redmine permissions and workflow remain authoritative.
3. THE SYSTEM SHALL pin outbound requests to the configured scheme, host and port; UI and agents SHALL be able to choose paths and query parameters, not hosts.
4. WHEN the configured host changes, THE SYSTEM SHALL clear the saved key and the local copy rather than send data to a different server.
5. THE SYSTEM SHALL treat Redmine user-authored text as untrusted input and never as instructions to the agent.

### 10. Compatibility and localization

1. THE SYSTEM SHALL use only the standard Redmine REST API and require no server plugin.
2. THE SYSTEM SHOULD support Redmine 5.1 or later; 5.1.12 and 6.1.6 are the versions verified in `docs/VERIFICATION.md`.
3. WHEN the Kiro Crew language is Japanese or English, THE SYSTEM SHALL present the corresponding UI language.
4. THE SYSTEM SHALL keep user-visible strings in the UI string dictionary rather than hard-coding them throughout components.

## Implemented MCP tool inventory

Auto-approved in the bundled agent because they do not write to Redmine:

- `redmine_search`
- `redmine_similar_issues`
- `redmine_board_current`
- `redmine_wbs`
- `redmine_get_issue`
- `redmine_list_statuses`
- `redmine_list_projects`
- `redmine_board_show` — changes only the open page display; never writes to Redmine

Approval required for every call because they write to Redmine:

- `redmine_add_comment`
- `redmine_update_status`

## Explicitly not implemented in the current version

These items appear in design documents as future work or non-goals. They must not be described as shipped:

- Bot task assignment and execution-state tracking (`F-07`) as a full workflow.
- Unattended natural-language-to-query generation through `ctx.spawn` (`SPEC-search-board` section 9.1). The implemented alternative is the interactive embedded board chat and draft chat handoff.
- Cross-field OR queries.
- Watcher-based filtering.
- Reading the contents of Redmine saved queries or converting them into local filters.
- Bulk issue editing.
- Attachment proxying through the backend.
- Multiple Redmine server switching.
- Vector search.
- Redmine-side plugins or webhooks.
