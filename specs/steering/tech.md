# 技術方針

## 採用技術

| 領域 | 採用 | 備考 |
| --- | --- | --- |
| エージェント実装 | Agent Development Kit（ADK, Python）`google-adk[mcp]` 2.14 系 | MCP 連携のため `mcp` extra を含める |
| 実行基盤 | Gemini Enterprise Agent Platform の Agent Runtime（旧 Vertex AI Agent Engine） | カスタムコンテナとしてデプロイする |
| デプロイ SDK | `google-cloud-aiplatform[agent_engines,adk]` 2.9 系に含まれる `agentplatform` パッケージ（`agentplatform.Client().runtimes`） | 旧 `vertexai.Client().agent_engines` は使わない |
| モデル | Gemini 3.5 Flash-Lite（`gemini-3.5-flash-lite`、`global` エンドポイント） | 環境変数で差し替え可能 |
| 言語・パッケージ管理 | Python 3.13、uv（`uv.lock` で固定） | |
| HTTP サーバー | FastAPI + uvicorn | Agent Runtime のコンテナ契約を実装する |
| インフラ | Terraform（google / google-beta provider） | state はローカル。チーム利用時に GCS backend へ移す |
| 静的解析・テスト | ruff、pytest | `make check` で一括実行 |

## 認証

- 開発者の認証は `gcloud auth login` と `gcloud auth application-default login`（ADC）で行う。サービスアカウントキーは発行しない。
- Terraform、デプロイ CLI、ローカル実行（`adk web`、`docker run`）はすべて ADC を使う。
- Agent Runtime 上のエージェントは専用サービスアカウントで動かし、必要最小限のロールだけを付与する。

## コーディング規約

- 環境ごとに変わる値は環境変数で受け取り、`sample_agent/config.py`（エージェント）と `deploy/settings.py`（デプロイ）で検証してから使う。コードの中に直接書かない。
- Agent Runtime が予約している環境変数（`GOOGLE_CLOUD_PROJECT`、`GOOGLE_CLOUD_LOCATION`、`PORT` など）はデプロイ設定から渡さない。`deploy/settings.py` が検出して止める。
- 認証情報を含む設定（MCP サーバーのヘッダーなど）は Secret Manager に置き、環境変数へはシークレット参照として渡す。Terraform state にも値を入れない。
- GCP にアクセスしない単体テストで、設定の検証、コンテナ契約、デプロイ設定の組み立てを確認する。
