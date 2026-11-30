# Redmine Board プレビュー

1. `ui/node_modules/.bin/vite build --config preview/vite.config.ts` で `preview/dist/` を作る。
2. `python3 preview/server.py --port 8765` を起動し、http://localhost:8765/ を開く。設定は画面の「設定」タブから入れる。
3. 検証用 Redmine を最初から使うなら `python3 preview/server.py --port 8765 --env ../redmine-board-testenv/env-51.json`（env ファイルは読むだけでコピーしない）。
4. `python3 preview/record.py` で応答を `preview/fixtures.json` に記録し、`bash preview/build_demo.sh` で Redmine 不要の `docs/demo/` を作る。
5. スクリーンショットは `python3 preview/shoot.py`（1280x800、日本語・英語）。
