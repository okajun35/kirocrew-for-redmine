# Redmine Board for Kiro Crew（日本語版）

**非公式です。** Redmine プロジェクトとは関係なく、承認も受けていません。

Redmine のチケット検索・一覧・カンバン・WBS・詳細確認を [Kiro Crew](https://github.com/kirodotdev/KiroCrew) の中で使い、そのままチケットを Kiro のエージェントに渡せます。エージェントは MCP でチケットを読み、作業をして、結果をコメントとして Redmine に返します。書き込みは必ずあなたの承認を経ます。

**Human manages. AI executes. One board.**

- Redmine プラグイン不要。標準 REST API だけで動きます。
- あなた本人の Redmine API キーを使うため、Redmine の権限とワークフローがそのまま適用されます。
- Redmine **5.1.12**、**6.1.6**、**7.0.4** で動作確認済み。5.1 以降を推奨します。


![カンバン](docs/screenshots/kanban-ja.png)

| 一覧 | WBS | 詳細 |
|---|---|---|
| ![一覧](docs/screenshots/list-ja.png) | ![WBS](docs/screenshots/wbs-ja.png) | ![詳細](docs/screenshots/issue-detail-ja.png) |

| 期間フィルター | WBS の凡例 |
|---|---|
| ![期間フィルター](docs/screenshots/list-date-filter-ja.png) | ![WBS の凡例](docs/screenshots/wbs-legend-ja.png) |

## 機能

| | |
|---|---|
| 検索 | 手元のコピーに対して、件名・説明・同期済みコメントをキーワード検索。`#123` でチケットを直接開きます。条件は保存されて次回も残ります。 |
| 絞り込み | プロジェクト / ステータス / 担当者 / トラッカーのプルダウンは、どれも同じ検索式を書き換えます。期間の絞り込みは「**どの日付で**」（更新日・作成日・期日・開始日・完了日）と「**いつ**」（今日・今週・過去 7/30 日・日付指定。期日と開始日では今後の期間も選べます）の 2 つのプルダウンです。 |
| 一覧 | ソートとページネーションのあるテーブル。列を選べます。キーワードがあるときは関連度順に並べられます。 |
| カンバン | 段階または担当者の列と件数表示、ドラッグ＆ドロップ。段階の列ではステータスを「未着手 / 対応中 / 確認待ち / 完了」にまとめます。既定では、解決・確認系の名前の未完了ステータスは「**確認待ち**」に入ります。ステータスを動かすドロップ先は、Redmine であなたに許可されている遷移先だけに絞ります。 |
| WBS | 親子のツリーと期間の棒（ガント）。進み具合は子から積み上げます。棒は「完了・予定・期日超過・遅れ気味・順調」の 5 段階の色分けで、色と件数の凡例があります。件名列の幅は変えられ、棒のそばに件名も出せます。 |
| 詳細 | サイドパネルに説明・コメント・履歴、添付ファイル、子チケット・関連チケット、似たチケット、コメント投稿、元の Redmine へのリンク。 |
| Kiro に依頼 | 「調査して」「実装方針を考えて」「修正して」が、同梱エージェント `redmine-board-assistant` で**下書き**チャットを開きます。送信はあなたが押します。 |
| ボードのチャット | 同梱エージェントとの埋め込みチャットで、いま開いている画面の内容を尋ねたり、画面に出す検索を切り替えさせたりできます。 |
| MCP ツール | Redmine に書き込まないため自動承認: `redmine_search`、`redmine_similar_issues`、`redmine_board_current`、`redmine_wbs`、`redmine_get_issue`、`redmine_list_statuses`、`redmine_list_projects`、`redmine_board_show`（画面表示だけ）。`redmine_board_current` は Kiro が今の画面を読むツール、`redmine_wbs` は検索式の WBS を要約するツールです。Redmine に書き込む `redmine_add_comment` と `redmine_update_status` は毎回あなたの承認が必要です。 |
| 言語 | Kiro Crew の言語設定に合わせて日本語・英語を切り替えます。 |

## セットアップ

1. **Redmine の管理者:** 管理 → 設定 → API で「RESTによるWebサービスを有効にする」をオン。
2. **あなた:** Redmine の「個人設定」→「APIアクセスキー」→「表示」でキーをコピー。
3. **インストール**（App Store またはローカルから）:

   ```sh
   kirocrew app install /path/to/redmine-board
   ```

4. **有効化するときにこのアプリを信頼する。** Redmine Board は Kiro Crew ゲートウェイの中で Python バックエンドを実行するため、このアプリ自体の信頼（trust）が必要です。App Store で有効化するときに表示される信頼の確認を許可するか、ダッシュボード → Apps → Redmine Board → *Trust* を開いてください。信頼されるまで、有効化は `app_execution_denied` で拒否されます。すべての第三者アプリを信頼するグローバルなスイッチ（`agent.apps_allow_third_party`）は不要です。
5. **有効化:** `kirocrew app enable redmine-board`（または Enable ボタン）。
6. サイドバーの **Redmine** → **設定** を開き、Redmine の URL と API キーを入れて「接続テスト」→「保存」。
7. 同じ設定画面の「同期するプロジェクト」で、検索・一覧・カンバン・WBS に出すプロジェクトを選んで保存します（親を選ぶと配下も含みます）。選んだプロジェクトのチケットを手元にコピーし、以降は 15 分ごとに差分を取り込みます。

## セキュリティ上の注意

- API キーはアプリのデータ領域（`~/.kiro/crew/apps/redmine-board/data/settings.json`、権限 0600）に保存されます。UI に返さず、ツールの結果やログにも出さず、Redmine へは `X-Redmine-API-Key` ヘッダーだけで送ります。
- 同期で選んだプロジェクトのチケット（本文・コメントを含む）は、アプリのデータ領域の `index.sqlite3`（権限 0600）に写します。見える範囲は API キーの持ち主と同じです。接続先を変えるとコピーは消えます。
- アンインストールしてもアプリのデータ領域（`~/.kiro/crew/apps/redmine-board/data/`。API キーを含む `settings.json` と手元のコピーがあります）は残ります。あわせて消すには `kirocrew app uninstall --purge-data redmine-board` でアンインストールするか、アンインストール後にそのディレクトリを削除してください。必要なら Redmine 側でもキーを無効化・再発行できます（個人設定 → APIアクセスキー → リセット）。
- 通信先は保存した base URL に限ります。UI とエージェントが指定できるのはパスとクエリだけで、ホストは変えられません。リダイレクトも追いません。ホストを変えると保存済みのキーは消えます。
- 設定の保存とボードからのステータス変更は所有者だけが行えます。アプリトークンからの呼び出しは拒否します。
- チケットの本文は信用できない入力です。MCP の結果では利用者が書いた文を `untrusted_content` に入れ、エージェントにはデータとして扱うよう指示し、書き込みツールは自動承認しません。
- 本文はホストのサニタイズ済み Markdown レンダラーで表示します。リンクは `http(s)` のみ開けます。

## 手元の Redmine で試す

```sh
docker run -d --name redmine6 -p 18082:3000 -e REDMINE_SECRET_KEY_BASE=change-me redmine:6
# REST API を有効にし、初期データ（ステータス・トラッカー・ロール）を投入
docker exec -e SECRET_KEY_BASE=change-me redmine6 rails runner \
  'Setting.rest_api_enabled = "1"; Redmine::DefaultData::Loader.load(language: "en"); puts User.find_by_login("admin").api_key'
# プロジェクト2件・ユーザー2人・チケット170件を投入（ユーザーのキーの出力先を表示）
python3 testenv/seed.py http://localhost:18082 <admin-api-key> /tmp/redmine-env.json
```

投入結果の出力は**アプリのディレクトリの外**に置いてください。`kirocrew app install` は作業ツリー全体をコピーするためです。

## Kiro Crew なしで画面を見る

`preview/` は、本物の UI と backend を Kiro Crew の外で動かします。画面の確認とスクリーンショット用です。使い方は [preview/README.md](preview/README.md)。

`docs/demo/` は検証用 Redmine の応答を記録した静的版です。Redmine もアプリの backend も不要です。次のようにローカルで配信して開いてください。

```sh
python3 -m http.server -d docs/demo 8000
# ブラウザで http://localhost:8000/ を開く
```

## 開発

```sh
python3 -m unittest discover -s tests                                  # コア + MCP（標準ライブラリのみ）
/path/to/KiroCrew/.venv/bin/python -m unittest discover -s backend/tests   # バックエンド（aiohttp が必要）
cd ui && npm install --legacy-peer-deps && npx tsc --noEmit -p . && npm run build
kirocrew app update redmine-board --source .
```

構成: `rb_core/`（Redmine クライアント・検索式・手元の SQLite+FTS5 コピーと同期。標準ライブラリのみ・共有）、`backend/`（ダッシュボード用ルート）、`mcp/server.py`（stdio MCP サーバー）、`agents/` + `skills/`（同梱エージェント）、`ui/`（React。`ui/dist/index.mjs` はコミット済み）。設計と検証の記録は `docs/SPEC.md`、`docs/SPEC-search-board.md`、`docs/SPEC-local-index.md`、`docs/SPEC-wbs.md`、`docs/VERIFICATION.md`。

## ライセンス

MIT
