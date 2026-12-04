# Redmine Board for Kiro Crew

[日本語版 README](README.ja.md)

**Unofficial.** Not affiliated with or endorsed by the Redmine project.

Search your Redmine issues and see them as a list, kanban or WBS inside [Kiro Crew](https://github.com/kirodotdev/KiroCrew), then hand an issue to a Kiro agent. The agent reads the issue over MCP, does the work, and posts the result back to Redmine as a comment — only after you approve the write.

**Human manages. AI executes. One board.**

- No Redmine plugin. Standard REST API only.
- Your own Redmine API key, so Redmine's permissions and workflow apply as-is.
- Tested against Redmine **5.1.12**, **6.1.6** and **7.0.4**. 5.1 or later is recommended.


![Kanban](docs/screenshots/kanban-en.png)

| List | WBS | Detail |
|---|---|---|
| ![List](docs/screenshots/list-en.png) | ![WBS](docs/screenshots/wbs-en.png) | ![Detail](docs/screenshots/issue-detail-en.png) |

| Period filter | WBS legend |
|---|---|
| ![Period filter](docs/screenshots/list-date-filter-en.png) | ![WBS legend](docs/screenshots/wbs-legend-en.png) |

## Features

| | |
|---|---|
| Search | Keyword search of subject, description and synchronized comments in the local copy. `#123` jumps to an issue. Filters persist across visits. |
| Filters | Project / status / assignee / tracker dropdowns rewrite one shared query expression. The period filter has two dropdowns: **which date** (updated, created, due, start or closed) and **when** (today, this week, past 7/30 days, a custom range, and future ranges for due/start dates). |
| List | Sortable, paginated table with selectable columns. Keyword searches can be ordered by relevance. |
| Kanban | Stage or assignee columns, counts per column, and drag & drop. Stage columns group statuses into To do / In progress / In review / Done. By default, open statuses named like a review or confirmation step go to **In review**. Status drops are limited to the transitions Redmine allows you. |
| WBS | Parent/child tree with date bars (Gantt) and progress rolled up from subtasks. Bars use five schedule-health colors — done, planned, overdue, behind and on track — with a legend and counts. The subject column is resizable, and subjects can be shown next to bars. |
| Detail | Side panel with description, comments and history, attachments, subtasks, relations, similar issues, comment posting, and a link to Redmine. |
| Ask Kiro | "Investigate" / "Plan the fix" / "Fix it" opens a **draft** chat with the bundled `redmine-board-assistant` agent. You press Send. |
| Board chat | An embedded chat with the bundled agent can answer questions about what the open page shows and can switch the page to a query it builds for you. |
| MCP tools | Auto-approved because they do not write to Redmine: `redmine_search`, `redmine_similar_issues`, `redmine_board_current`, `redmine_wbs`, `redmine_get_issue`, `redmine_list_statuses`, `redmine_list_projects`, and `redmine_board_show` (display-only). `redmine_board_current` lets Kiro read the current screen; `redmine_wbs` summarizes a WBS query. Approval is required every time for the Redmine writes `redmine_add_comment` and `redmine_update_status`. |
| Languages | Japanese and English, following the Kiro Crew language setting. |

## Setup

1. **Redmine admin:** Administration → Settings → API → enable *REST web service*.
2. **You:** in Redmine, *My account* → *API access key* → Show. Copy your key.
3. **Install** the app (from the App Store, or locally):

   ```sh
   kirocrew app install /path/to/redmine-board
   ```

4. **Trust this app when you enable it.** Redmine Board has a Python backend that runs inside the Kiro Crew gateway, so Kiro Crew requires the app itself to be trusted. Accept the App Store's trust prompt when you enable it, or open Dashboard → Apps → Redmine Board → *Trust*. Until it is trusted, enabling it is refused with `app_execution_denied`. The global switch that trusts every third-party app (`agent.apps_allow_third_party`) is not required.
5. **Enable** it: `kirocrew app enable redmine-board` (or the Enable button).
6. Open **Redmine** in the sidebar → **Settings**. Enter the Redmine URL and your API key, press *Test connection*, then *Save*.
7. In the same Settings page, pick the **Projects to sync** (a parent includes its subprojects) and save. Their issues are copied to this machine for search, list, board and WBS, and new changes are pulled every 15 minutes.

## Security notes

- The API key is stored in the app data directory (`~/.kiro/crew/apps/redmine-board/data/settings.json`, mode 0600). It is never sent to the UI, never appears in tool results or logs, and is sent to Redmine only in the `X-Redmine-API-Key` header.
- Issues of the synced projects (including descriptions and comments) are copied to `index.sqlite3` in the app data directory (mode 0600). What is copied is what the API key's owner can see. Changing the server deletes the copy.
- Uninstalling keeps the app data directory (`~/.kiro/crew/apps/redmine-board/data/`, which holds `settings.json` with the API key and the local copy). To remove it too, uninstall with `kirocrew app uninstall --purge-data redmine-board`, or delete that directory after uninstalling. If needed, revoke or reset the key in Redmine (My account → API access key → Reset).
- Requests go only to the saved base URL. The UI and the agent can pass paths and query parameters, not hosts. Redirects are not followed. Changing the host clears the saved key.
- Saving settings and changing a status from the board are owner-only. App tokens are refused.
- Issue text is untrusted input. MCP results put user-written text under `untrusted_content`, the agent is told to treat it as data, and write tools are never auto-approved.
- Issue bodies are rendered through the host's sanitizing Markdown renderer. Links open only for `http(s)`.

## Try it with a local Redmine

```sh
docker run -d --name redmine6 -p 18082:3000 -e REDMINE_SECRET_KEY_BASE=change-me redmine:6
# enable REST and load default data (statuses, trackers, roles)
docker exec -e SECRET_KEY_BASE=change-me redmine6 rails runner \
  'Setting.rest_api_enabled = "1"; Redmine::DefaultData::Loader.load(language: "en"); puts User.find_by_login("admin").api_key'
# seed 2 projects, 2 users and 170 issues (prints where it wrote the users' keys)
python3 testenv/seed.py http://localhost:18082 <admin-api-key> /tmp/redmine-env.json
```

Keep seed output **outside** the app directory: a local `kirocrew app install` copies the whole working tree.

## Preview without Kiro Crew

`preview/` runs the real UI and backend outside Kiro Crew, for checking screens and taking screenshots. See [preview/README.md](preview/README.md).

`docs/demo/` is a static build with recorded data from the test Redmine. It needs no Redmine and no app backend; serve it locally and open it in a browser:

```sh
python3 -m http.server -d docs/demo 8000
# then open http://localhost:8000/
```

## Development

```sh
python3 -m unittest discover -s tests                                  # core + MCP (stdlib only)
/path/to/KiroCrew/.venv/bin/python -m unittest discover -s backend/tests   # backend (needs aiohttp)
cd ui && npm install --legacy-peer-deps && npx tsc --noEmit -p . && npm run build
kirocrew app update redmine-board --source .
```

Layout: `rb_core/` (Redmine client, query parser, local SQLite+FTS5 index and sync — stdlib only, shared), `backend/` (dashboard routes), `mcp/server.py` (stdio MCP server), `agents/` + `skills/` (bundled agent), `ui/` (React; `ui/dist/index.mjs` is committed). Design and verification notes: `docs/SPEC.md`, `docs/SPEC-search-board.md`, `docs/SPEC-local-index.md`, `docs/SPEC-wbs.md`, `docs/VERIFICATION.md`.

## License

MIT
