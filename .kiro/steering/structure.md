# Repository structure — Redmine Board

```text
.
├── .kiro/                  Kiro steering and spec summaries for reviewers
├── .devin/skills/          Repository-local agent development notes
├── agents/                 Bundled Kiro agent definition
├── assets/                 App icon
├── backend/                Kiro Crew backend routes and tests
├── docs/
│   ├── SPEC*.md            Detailed Japanese design documents
│   ├── VERIFICATION.md     Verified Redmine/Kiro Crew behavior
│   ├── demo/               Generated static demo (committed)
│   └── screenshots/        Generated screenshots (committed)
├── mcp/server.py           stdio MCP server, standard library only
├── preview/                Local harness for UI, screenshots and static demo
├── rb_core/                Shared standard-library Python core
├── skills/redmine-assistant/ Bundled agent skill
├── testenv/                Docker Redmine seeding and verification scripts
├── tests/                  Core and MCP unit tests (standard library only)
├── ui/                     React app; dist/index.mjs is committed
├── app.json                Kiro Crew app manifest
├── README.md               English README
└── README.ja.md            Japanese README
```

## Roles

- `rb_core/` is shared by backend and MCP. Keep it free of third-party dependencies.
- `backend/` adapts the core to Kiro Crew App Kit HTTP routes.
- `mcp/server.py` adapts the core to agent tools. It is stateless and rereads settings for each call.
- `ui/src/` contains the React source. `ui/dist/index.mjs` is a generated artifact but must be committed for the app to load.
- `preview/` is not part of the installed runtime. It runs the real UI and backend handlers outside Kiro Crew for screenshots and demo fixtures.
- `docs/demo/` is generated from recorded responses and can be opened without Redmine or a server-side backend.
- `testenv/` creates disposable verification data. Environment files containing API keys must stay outside this repository.

Generated or runtime locations that must not be committed include `data/`, `preview/.data/`, `preview/dist/`, `tmp/`, `ui/node_modules/` and `testenv/env-*.json`.
