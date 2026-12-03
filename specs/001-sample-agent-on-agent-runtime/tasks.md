# 001 タスク

設計は [design.md](design.md) を参照。完了条件のコマンドはリポジトリのルートで実行する。

## 実装

- [x] T-01 リポジトリ構成とステアリング文書を作る（EXT-03）
  - 完了条件：`specs/steering/` の 3 文書と `docs/adr/` がある
- [x] T-02 エージェント本体を実装する：`config.py`、`agent.py`、`prompts.py`、`tools/builtin.py`（AGT-01〜03, EXT-04）
  - 完了条件：`tests/test_config.py`、`tests/test_agent.py` が通る
- [x] T-03 MCP ツールセットの組み立てを実装する：`tools/mcp.py`（EXT-01）
  - 完了条件：`MCP_SERVERS_JSON` 指定時に `McpToolset` が追加されるテストが通る
- [x] T-04 コンテナ契約のサーバーを実装する：`server/contract.py`、`server/main.py`、`server/adk.py`（DEP-02, DEP-03, EXT-02, EXT-04）
  - 完了条件：`tests/test_server.py` が通る
- [x] T-05 Dockerfile と `.dockerignore` を作る（DEP-01, SEC-03）
  - 完了条件：`make docker-build` が成功し、コンテナで `GET /` が 200、`create_session` が成功する
- [x] T-06 デプロイ CLI を実装する：`deploy/settings.py`、`deploy/cli.py`（DEP-04〜07, COST-01, COST-02）
  - 完了条件：`tests/test_deploy.py` が通り、`make deploy-dry-run` が設定を表示する
- [x] T-07 Terraform で共有インフラを定義する（COST-03, COST-04, SEC-02, SEC-04）
  - 完了条件：`terraform validate` が成功する
- [x] T-08 Makefile と README を整える（SEC-01, QA-02）
  - 完了条件：`make check` が成功する
- [x] T-19 `MEMORY_BACKEND=memory_bank` で記憶を検索できるようにする（EXT-05）
  - 完了条件：`make check` が成功する

## デプロイ前の準備（手作業）

- [ ] T-09 `make auth` でローカル認証を行う
- [ ] T-10 `infra/terraform/terraform.tfvars` を作り、`make tf-init tf-apply` を実行する
- [ ] T-11 `agents/sample_agent/.env` を作り、`RUNTIME_SERVICE_ACCOUNT` に Terraform の出力を設定する

## デプロイ後の検証

- [ ] T-12 `make deploy` でリソースを作成する。U-1、U-3 の結果を design.md に書く
- [ ] T-13 `make query MSG="東京の今の時刻は？"` でツール呼び出しを含む応答を確認する
- [ ] T-14 コンソールのプレイグラウンドで応答を確認する
- [ ] T-15 コールドスタート時間を計測する（U-4）
- [ ] T-16 `SESSION_BACKEND=managed` で再デプロイし、セッションが保存されるか確認する（U-2）
- [ ] T-17 `RUNTIME_MEMORY=1Gi` で起動するか確認する（U-6）
- [ ] T-18 検証が終わったら `make delete` でリソースを削除する

## 後続の仕様候補

- 002-multi-agent-a2a：マルチエージェントの考慮点の検証。GE App への登録（U-5）は、002 の任意要件（REQ-GEA）として扱う
- 003-failure-injection / 004-identity-observability：002 の要件を、設計の段階で分割するかを決める
- mcp-integration：具体的な MCP サーバーとの接続と認証方式
- ci：`make check` の CI 化、Workload Identity Federation によるデプロイ
