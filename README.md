# gcp-multi-agent-lab

業務でマルチエージェントを作るときの考慮点を、Google Cloud 上で検証するためのリポジトリです。ADK（Agent Development Kit）で実装したエージェントを、Gemini Enterprise Agent Platform の Agent Runtime にカスタムコンテナとしてデプロイする構成（001）を土台に、A2A によるマルチエージェント構成と障害注入の検証（002）を進めます。費用を抑えた既定値（インスタンスを 0 台まで縮退、上限 1 台）で動かします。

## 記事ごとのコードの状況

このリポジトリには、まだ公開していない記事のためのコードも含まれます。「作成中」のコードは、変更や不足があります。

| 記事 | 区分 | 主なコード | 作成済みの範囲 | 未作成・未確認 |
| --- | --- | --- | --- | --- |
| 1 状態の置き場所 | 作成中 | `agents/sample_agent/`、`shared/expense/experiments/`（`restart`、`memory_ops`、`firestore_ops`）、`articles/01-base-and-state/` | ローカル（メモリ、SQLite、Firestore エミュレータ）。クラウド（Sessions / Memory Bank、埋め込みモデルの比較） | 実環境の Firestore、作者の動作確認 |
| 2 分割単位 | 作成中 | `shared/expense/expense/`、`shared/expense/server/`、`experiments/split_compare.py` | ローカル（サブエージェントと A2A の比較） | Agent Runtime へのデプロイ、DB のタスクストア、一時リソースの作成と削除 |
| 3 障害注入 | 作成中 | `expense/common/faults.py`、`experiments/`（`scenarios`、`runner`、`classify`） | ローカル（スタブモデル） | 実モデルでの確認、認証の拒否（クラウド） |
| 4 権限の分離とトレース | 未着手 | なし（`articles/04-permissions-tracing/` は計画だけ） | なし | すべて |
| 5 RAG と文書の更新 | 作成中 | `expense/rag/`、`experiments/rag_*.py`、`expense/data/` | ローカル（検索、部署の絞り込み、取り込み） | Vertex AI Search、RAG Engine |

「作成済み」にする記事は、まだありません。記事を公開する時点で、コードがそろい、作者の動作確認が終わったものを「作成済み」にします。

## 動作確認の状況

| 項目 | 区分 | 動作確認 |
| --- | --- | --- |
| 001 単体エージェントのデプロイ | クラウド | 未実施 |
| 002 マルチエージェント（A2A）、障害注入 | ローカル、クラウド | 未実施 |

動作確認は、作者が実機で手動で行い、確認が終わった項目から「確認済み」に更新します。

- 仕様（SDD）：[specs/](specs/README.md)
- 設計判断：[docs/adr/](docs/adr/)

## 構成

```text
agents/sample_agent/   001：ADK エージェント、コンテナ用サーバー、Dockerfile、デプロイ CLI
infra/terraform/       001：API 有効化、ランタイム用サービスアカウント、IAM、任意の AR / Secret / 予算
shared/expense/        002：全記事で共通のマルチエージェント（orchestrator、専門エージェント 2 つ）
articles/              002：記事ごとのフォルダ（タスク、予測、その記事のクラウドのリソース）
specs/                 要件・設計・タスク
```

002 は、リポジトリを層ではなく記事で分けています。各記事のフォルダに、理解したいこと、タスク、実行前の予測、その記事のためのクラウドのリソースがあります。

詳細は [specs/steering/structure.md](specs/steering/structure.md) を参照してください。

## 前提ツール

- gcloud CLI
- uv（Python 3.13 は uv が用意します）
- Docker（ローカルでコンテナを動かす場合と、`--mode image` でデプロイする場合）
- Terraform 1.9 以上

## 認証

開発者の認証は、`gcloud` コマンドによるローカル認証だけで行います。サービスアカウントキーは使いません。

```bash
make auth
# 実行内容:
#   gcloud auth login                       # gcloud CLI 用
#   gcloud auth application-default login   # Terraform / SDK / adk web 用（ADC）
gcloud config set project <PROJECT_ID>
gcloud auth application-default set-quota-project <PROJECT_ID>
```

## 手順

### 1. ローカルで開発する

```bash
make setup                                   # 依存関係のインストール
cp agents/sample_agent/.env.example agents/sample_agent/.env   # GOOGLE_CLOUD_PROJECT を設定
make check                                   # lint・単体テスト・terraform validate
make web                                     # ADK の開発 UI（http://localhost:8000）
make docker-run                              # コンテナを :8080 で起動（ADC をマウント）
```

コンテナに直接問い合わせる例です。

```bash
curl -s localhost:8080/api/stream_reasoning_engine -H 'content-type: application/json' \
  -d '{"class_method":"stream_query","input":{"user_id":"u1","message":"東京の今の時刻は？"}}'
```

### 2. インフラを作る

```bash
cp infra/terraform/terraform.tfvars.example infra/terraform/terraform.tfvars   # project_id などを設定
make tf-init tf-plan tf-apply
```

出力の `runtime_service_account_email` を `agents/sample_agent/.env` の `RUNTIME_SERVICE_ACCOUNT` に設定します。

### 3. デプロイする

```bash
make deploy-dry-run      # 送信する設定を確認
make deploy              # ローカルの Dockerfile とソースを送り、Agent Runtime 側でビルド・起動
make query MSG="東京の今の時刻は？"
make list
make delete              # 検証が終わったら削除
```

ビルド済みイメージをデプロイする場合は、Terraform で `enable_artifact_registry = true` にしてから、イメージを push し、`.env` の `IMAGE_URI` を設定して `make deploy-image` を実行します。

```bash
gcloud auth configure-docker us-central1-docker.pkg.dev
docker build --platform linux/amd64 -t us-central1-docker.pkg.dev/<PROJECT_ID>/agents/sample-agent:v1 agents/sample_agent
docker push us-central1-docker.pkg.dev/<PROJECT_ID>/agents/sample-agent:v1
```

## 費用

既定値では、リクエストを処理している時間だけコンピュートが課金されます。見積もりと既定値の理由は [design.md 9 章](specs/001-sample-agent-on-agent-runtime/design.md#9-費用の見積もり) と [ADR-0004](docs/adr/0004-cost-minimized-defaults.md) を参照してください。`terraform.tfvars` に `billing_account_id` を設定すると、月次の予算アラートが作られます。

## 拡張

| やりたいこと | 方法 |
| --- | --- |
| MCP サーバーのツールを使う | ローカルでは `.env` に `MCP_SERVERS_JSON` を書く。Agent Runtime では Terraform の `enable_mcp_secret = true` を適用し、Secret に定義を登録して `MCP_SERVERS_SECRET` を設定する |
| ツールを追加する | `sample_agent/tools/` に関数を書き、`tools/__init__.py` の `build_tools()` に加える |
| 会話履歴を保持する | `.env` で `SESSION_BACKEND=managed` にして再デプロイする（Sessions / Memory Bank は別料金） |
| エージェントを増やす | `agents/sample_agent` を複製し、パッケージ名と `AGENT_DISPLAY_NAME` を変える |
| GE App と連携する | 後続の仕様で扱う（[design.md 7.2](specs/001-sample-agent-on-agent-runtime/design.md#72-ge-app-連携req-ext-02)） |
