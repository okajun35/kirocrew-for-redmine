#!/usr/bin/env bash
# Build the standalone static demo into docs/demo/. Input fixtures come from
# preview/record.py; neither Redmine nor preview/server.py is needed at view time.
set -euo pipefail
cd "$(dirname "$0")/.."

fixtures="${1:-preview/fixtures.json}"
if [ ! -f "$fixtures" ]; then
  echo "fixtures not found: $fixtures (run preview/record.py first)" >&2
  exit 1
fi

ui/node_modules/.bin/vite build --config preview/vite.config.ts
rm -rf docs/demo
mkdir -p docs/demo
cp -R preview/dist/assets docs/demo/assets

python3 - "$fixtures" <<'PY'
import json
from pathlib import Path
import sys

fixtures_path = Path(sys.argv[1])
fixtures = fixtures_path.read_text(encoding="utf-8")
# Validate JSON before shipping it, then escape '<' so issue text can never
# close the script element when embedded in HTML.
parsed = json.loads(fixtures)
safe = json.dumps(parsed, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
html = Path("preview/dist/index.html").read_text(encoding="utf-8")
tag = '<script src="./fixtures.js"></script>\n    '
needle = '<script type="module"'
if needle not in html:
    raise SystemExit("module script tag not found in built index.html")
html = html.replace(needle, tag + needle, 1)
html = html.replace("<title>Redmine Board preview</title>", "<title>Redmine Board static demo</title>")
Path("docs/demo/index.html").write_text(html, encoding="utf-8")
Path("docs/demo/fixtures.js").write_text("window.__RB_FIXTURES=" + safe + ";\n", encoding="utf-8")
print("wrote docs/demo/ (index.html, fixtures.js, assets)")
PY
