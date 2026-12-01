# Tasks — Redmine Board

This checklist summarizes implementation state. Checked items are present in this repository. Unchecked items are not implemented and must not be described as shipped.

Detailed requirements and design notes are linked from [requirements.md](requirements.md) and [design.md](design.md).

## 1. Verification foundation

- [x] Create disposable Redmine 5.1 and 6.x Docker environments with REST enabled.
- [x] Seed demo projects, users and 170 issues.
- [x] Verify REST search, pagination, authentication, status transitions and write behavior in `docs/VERIFICATION.md`.
- [x] Verify Kiroween submission requirements in `docs/VERIFICATION.md` V-13.
- [ ] Verify `ctx.spawn` unattended natural-language query generation (`V-20`).

## 2. Connection and security

- [x] Save Redmine base URL and user API key in app data with mode `0600`.
- [x] Test connections with `/users/current.json`.
- [x] Pin REST requests to the configured base URL and reject redirects.
- [x] Keep the API key out of UI responses, MCP arguments/results and logs.
- [x] Owner-gate backend writes and reject app tokens.
- [x] Treat Redmine user-authored text as untrusted input in MCP results and agent instructions.
- [x] Render issue text through sanitizing Markdown rendering and restrict external links to `http(s)`.

## 3. Local copy and synchronization

- [x] Add sync-root project selection to Settings, including subproject handling.
- [x] Copy selected issues into SQLite with mode `0600` and WAL.
- [x] Index subject, description and comments in FTS5 trigram.
- [x] Implement first sync, incremental sync every 15 minutes in the backend process, manual sync, and daily full checks.
- [x] Implement closed-issue policy (`all`, recent year, none).
- [x] Show sync status and errors in the UI.
- [ ] Move synchronization to Kiro Crew `ctx.job` / script cron after `V-24` is verified.

## 4. Search, list, board and detail

- [x] Implement the shared query expression parser and SQL conversion.
- [x] Implement keyword search over subject, description and synchronized comments.
- [x] Implement direct issue opening with `#123`.
- [x] Implement project/status/assignee/tracker dropdown filters that rewrite the query expression.
- [x] Implement the two-part period filter (date field plus range).
- [x] Implement preset tabs with counts.
- [x] Implement saved views.
- [x] Implement the sortable, paginated list with selectable columns and relevance ordering.
- [x] Implement stage and assignee kanban axes with counts.
- [x] Implement default stage mapping, including review/confirmation-like open statuses in the `In review` column.
- [x] Implement drag-and-drop status changes limited by `allowed_statuses` and re-read confirmation.
- [x] Implement drag-and-drop assignee changes on the assignee axis.
- [x] Implement issue detail side panel with description, comments, history, attachments, children, relations and Redmine link.
- [x] Implement in-app `#123` links in rendered text.
- [x] Implement comment posting with preview and posting-account display.
- [x] Implement local FTS5 similar-issue search.
- [ ] Implement backend-proxied attachment images.
- [ ] Implement bulk editing.
- [ ] Implement Redmine saved-query import or editing (REST cannot read query filters; see `V-21`).

## 5. WBS

- [x] Build parent/child WBS trees from the local copy with ancestor/descendant context rows.
- [x] Implement grouping by project, category, version, assignee or none.
- [x] Roll dates, progress, leaf counts and health up to parents and groups.
- [x] Implement five-level health colors: done, planned, overdue, behind and on track.
- [x] Add the legend with colors, names, counts and rule tooltips.
- [x] Add date bars, single-date diamonds, expected-progress markers and today line.
- [x] Make the subject column resizable and persist the width.
- [x] Add subject labels next to bars and persist the toggle.
- [ ] Add drag editing of dates in WBS (currently intentionally out of scope).
- [ ] Add predecessor/successor arrows (currently intentionally out of scope).

## 6. Kiro integration and MCP

- [x] Bundle the `redmine-board-assistant` agent.
- [x] Bundle the `redmine-assistant` skill.
- [x] Implement draft chat handoff for `Investigate`, `Plan the fix` and `Fix it` with `autoSend: false`.
- [x] Implement the embedded board chat using the bundled agent.
- [x] Implement the stdio MCP server using only the Python standard library.
- [x] Implement read tools: `redmine_search`, `redmine_similar_issues`, `redmine_get_issue`, `redmine_list_statuses`, `redmine_list_projects`.
- [x] Implement page/display tools: `redmine_board_current`, `redmine_wbs`, `redmine_board_show`.
- [x] Implement write tools: `redmine_add_comment`, `redmine_update_status`.
- [x] Auto-approve only non-Redmine-write tools in the bundled agent; require approval for write tools.
- [x] Confirm in a real Kiro Crew smoke test that the MCP tools can reach a localhost Redmine and post an approved comment (`V-10`).
- [ ] Implement full Bot task assignment and execution-state tracking (`F-07`).
- [ ] Implement unattended natural-language-to-query generation through `ctx.spawn` (`SPEC-search-board` section 9.1).

## 7. Localization, preview and documentation

- [x] Implement Japanese and English UI strings.
- [x] Keep `ui/dist/index.mjs` committed.
- [x] Add the preview harness that runs the real UI and backend outside Kiro Crew.
- [x] Add the static demo in `docs/demo/`.
- [x] Add English and Japanese screenshots in `docs/screenshots/`.
- [x] Document setup, security notes, development and testing in `README.md` and `README.ja.md`.
- [x] Add `.kiro/` steering and spec summaries for public review.
- [ ] Add continuous integration after the public repository is created.
- [ ] Add the Kiroween demo video link after the author records and publishes it.

## 8. Distribution

- [x] Include MIT license.
- [x] Mark the app as unofficial and not endorsed by the Redmine project.
- [x] Prepare App Store metadata in `app.json`.
- [ ] Submit or update the Kiro Crew App Store listing request.
- [ ] Resolve final naming/trademark review before public submission (`D-5`).
