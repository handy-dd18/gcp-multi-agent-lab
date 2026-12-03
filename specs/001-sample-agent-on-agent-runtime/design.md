# 001 設計：ADK エージェントの Agent Runtime へのデプロイ基盤

要件は [requirements.md](requirements.md) を参照。主要な判断の経緯は ADR に分けた。

- [ADR-0001 モノレポ構成](../../docs/adr/0001-monorepo-layout.md)
- [ADR-0002 Dockerfile によるソースデプロイ](../../docs/adr/0002-dockerfile-source-deploy.md)
- [ADR-0003 カスタムコンテナで AdkApp を包む](../../docs/adr/0003-custom-container-with-adkapp.md)
- [ADR-0004 費用を抑える既定値](../../docs/adr/0004-cost-minimized-defaults.md)

## 1. 全体構成

```mermaid
flowchart LR
  dev["開発者 PC<br/>gcloud ADC"]
  subgraph repo["リポジトリ"]
    tf["infra/terraform"]
    src["agents/sample_agent<br/>Dockerfile + ソース"]
  end
  subgraph gcp["GCP プロジェクト"]
    api["API 有効化 / IAM<br/>ランタイム用 SA / 予算"]
    subgraph ar["Agent Runtime（reasoningEngines）"]
      c["コンテナ<br/>FastAPI + AdkApp + ADK Agent"]
    end
    gem["Gemini 3.5 Flash-Lite<br/>（global）"]
    sm[("Secret Manager<br/>MCP 設定（任意）")]
  end
  mcp["リモート MCP サーバー（任意）"]
  ge["GE App（将来）"]

  dev -- terraform apply --> tf --> api
  dev -- "deploy.cli deploy<br/>（source_packages + image_spec）" --> src --> ar
  dev -- "deploy.cli query" --> ar
  c --> gem
  sm -. env var .-> c
  c -. Streamable HTTP .-> mcp
  ge -. stream_query .-> ar
```

インフラ（共有で変更が少ないもの）は Terraform、Agent Runtime リソース（コードと同じ周期で変わるもの）はデプロイ CLI が管理する。両者の境界は [structure.md](../steering/structure.md) に書いた。

## 2. エージェント（`sample_agent/`）

| 要素 | 内容 | 要件 |
| --- | --- | --- |
| `agent.py` | `build_agent(settings)` が `Agent` を組み立てる。`root_agent` はモジュール読み込み時に環境変数から作る | AGT-01, AGT-04 |
| モデル | `Gemini(model=..., client_kwargs={"enterprise": True, "location": MODEL_LOCATION})`。Agent Runtime のリージョン（`us-central1`）とモデルのエンドポイント（`global`）を分ける | AGT-02 |
| `tools/builtin.py` | `get_current_time(timezone)`。外部依存なし | AGT-03 |
| `tools/mcp.py` | `MCP_SERVERS_JSON` の各要素から `McpToolset`（Streamable HTTP）を作る。ツール名には `<name>_` の接頭辞を付け、サーバー間の衝突を避ける | EXT-01 |
| `tools/__init__.py` | `build_tools(settings)` が組み込みツールと MCP ツールセットを結合する。ツール追加の入口はここに限る | EXT-01 |
| `config.py` | 環境変数を `AgentSettings` に変換し、値を検証する。不正な値は起動時に `ConfigError` で止める | AGT-02, EXT-04 |

モデルのロケーションを `client_kwargs` で渡すのは、Agent Runtime が `GOOGLE_CLOUD_LOCATION` を予約しており、環境変数でモデルのエンドポイントを `global` に向けられないためである。ADK の `Gemini` は `client_kwargs` をイベントループごとに作るクライアントへ適用するので、`api_client` を上書きする方法（クライアントが一つに固定され、別のイベントループから使うと閉じたループを参照する）より安全である。

### 環境変数（エージェント）

| 変数 | 既定値 | 説明 |
| --- | --- | --- |
| `AGENT_NAME` | `sample_agent` | ADK のエージェント名 |
| `MODEL` | `gemini-3.5-flash-lite` | モデル ID |
| `MODEL_LOCATION` | `global` | Gemini のエンドポイント |
| `SESSION_BACKEND` | `memory` | `memory` または `managed`（4 章） |
| `MEMORY_BACKEND` | `none` | `none` または `memory_bank`（4 章） |
| `MCP_SERVERS_JSON` | 空 | MCP サーバー定義の JSON 配列。Agent Runtime では Secret Manager から注入する |
| `LOG_LEVEL` | `INFO` | サーバーのログレベル |

`MCP_SERVERS_JSON` の形式は次のとおり。`headers` と `tool_filter` は省略できる。

```json
[{"name": "docs", "url": "https://example.com/mcp",
  "headers": {"Authorization": "Bearer ..."}, "tool_filter": ["search"], "timeout_seconds": 30}]
```

## 3. コンテナ（`Dockerfile`、`server/`）

### 3.1 コンテナ契約

Agent Runtime のコンテナ契約に合わせ、次のルートを実装する（REQ-DEP-02）。

| ルート | 用途 | 応答 |
| --- | --- | --- |
| `GET /` | ヘルスチェック（liveness / readiness） | `{"status": "ok"}` |
| `POST /api/reasoning_engine` | `api_mode` が `""` または `"async"` のメソッド | `{"output": ...}` |
| `POST /api/stream_reasoning_engine` | `api_mode` が `"stream"` または `"async_stream"` のメソッド | NDJSON。1 行に 1 つの `{"output": ...}` |

リクエスト本文は両ルートとも `{"class_method": "<名前>", "input": {...}}` である。サーバーは `server/contract.py` の `CLASS_METHODS` に載ったメソッドだけを、ルートごとの許可リストで受け付ける（REQ-DEP-03）。許可リストがないと、`getattr` で `AdkApp` の任意の属性を呼び出せてしまう。

`CLASS_METHODS` はデプロイ時の `class_methods` 宣言にもそのまま使う。Agent Runtime の SDK はこの宣言からクライアント側のメソッド（`runtime.stream_query(...)` など）を生成するので、サーバーの許可リストと宣言が一つの定義から作られることで、両者のずれを防げる。宣言するメソッドは次の 13 個で、すべて `AdkApp.register_operations()` に含まれることを単体テストで確認している。

- `""`：`get_session`、`list_sessions`、`create_session`、`delete_session`
- `"async"`：`async_get_session`、`async_list_sessions`、`async_create_session`、`async_delete_session`、`async_add_session_to_memory`、`async_search_memory`
- `"stream"`：`stream_query`
- `"async_stream"`：`async_stream_query`、`streaming_agent_run_with_events`

### 3.2 リクエスト処理

`server/main.py` は起動時（FastAPI の lifespan）に `AdkApp` を一度だけ作り、`set_up()` を呼ぶ。

リクエストを受けると、メソッドを呼ぶ前に `inspect.signature(...).bind(**input)` で引数を検証し、合わなければ 400 を返す。呼び出し時の `TypeError` で判定すると、メソッド内部の不具合で起きた `TypeError` まで入力の誤りとして 400 にしてしまうためである。宣言済みでも `AdkApp` に存在しないメソッドは 501、メソッド内部の例外は 500 を返す。

メソッドの種類ごとに次のように実行する。

- 同期メソッド（`create_session` など）はスレッドプールで実行する。`AdkApp` の同期メソッドは内部でイベントループを回すため、そのまま呼ぶとサーバーのイベントループを止める。
- 同期ジェネレーター（`stream_query`）は `iterate_in_threadpool` で 1 チャンクずつ取り出す。
- 非同期メソッドと非同期ジェネレーターはそのまま `await` / `async for` する。
- ストリームの途中で例外が起きた場合、HTTP ステータスは送信済みなので、最後の行に `{"error": "..."}` を書いて終える。

### 3.3 イメージ

- マルチステージビルド。builder で `uv sync --frozen --no-dev` により `/opt/venv` を作り、runtime ステージには venv とソースだけをコピーする（ローカルビルドで約 435MB）。
- 実行ユーザーは UID 10001（REQ-SEC-03）。
- 待ち受けポートは `PORT`（既定 8080）。
- `.dockerignore` は許可リスト方式で、`pyproject.toml`、`uv.lock`、`sample_agent/`、`server/` 以外を除外する。`.env` や `.venv` がイメージに入らない。

## 4. セッションとメモリ

`SESSION_BACKEND` で切り替える（REQ-EXT-04）。

| 値 | 実装 | 費用 | 制約 |
| --- | --- | --- | --- |
| `memory`（既定） | `InMemorySessionService` / `InMemoryMemoryService` | 追加費用なし | インスタンスが 0 台に縮退する、または再起動すると会話履歴が消える。`max_instances` が 2 以上だと、別インスタンスに振られたリクエストからセッションが見えない |
| `managed` | `AdkApp` の既定の動作。ランタイムに `GOOGLE_CLOUD_AGENT_ENGINE_ID` があれば Agent Platform Sessions / Memory Bank を使う | Sessions / Memory Bank の料金が別にかかる | カスタムコンテナにも当該環境変数が注入される（8 章の U-2） |

検証の初期段階では、単発の問い合わせとツール呼び出しの確認が中心になるので `memory` を既定にした。複数ターンの会話を検証するとき、または GE App と連携するときは `managed` に切り替える。

`MEMORY_BACKEND=memory_bank`（REQ-EXT-05）は、エージェントに ADK の `PreloadMemoryTool` を加える。このツールは、モデルを呼ぶ前に、利用者の発言で記憶を検索する。`SESSION_BACKEND=managed` が前提で、組み合わせが違えば起動時に `ConfigError` で止める。記憶の生成はモデルのトークンを使うので（[ADR-0007](../../docs/adr/0007-managed-sessions-for-lab.md)）、ターンごとの自動生成はせず、クライアントが `async_add_session_to_memory` を呼んだときだけ行う。

`AdkApp` は条件を満たさないと黙って in-memory に切り替わるので、サーバーは起動時に、使っている Session と Memory のサービスのクラス名をログに出す。

## 5. デプロイ（`deploy/`）

### 5.1 方式

既定はソースデプロイ（`--mode source`）とし、イメージデプロイ（`--mode image`）も選べるようにした（REQ-DEP-04）。理由は [ADR-0002](../../docs/adr/0002-dockerfile-source-deploy.md) に書いた。

| 方式 | SDK に渡す設定 | 必要なもの |
| --- | --- | --- |
| source（既定） | `source_packages=[Dockerfile, pyproject.toml, uv.lock, sample_agent, server]`、`image_spec={}` | なし。SDK がファイルを tar.gz にまとめ、base64 でリクエストに埋め込む |
| image | `container_spec={"image_uri": IMAGE_URI}` | Artifact Registry（Terraform の `enable_artifact_registry = true`）と、ローカルでの `docker build` / `docker push` |

ソースデプロイのアーカイブには 8MB の上限がある。`deploy/cli.py` は送信前に合計サイズを確かめ、SDK がディレクトリをそのままアーカイブすることに合わせて `__pycache__` を削除する。現状のアーカイブは約 80KB である。

### 5.2 処理の流れ

```mermaid
sequenceDiagram
  participant D as deploy.cli
  participant S as agentplatform SDK
  participant R as Agent Runtime
  D->>D: .env 読み込み、DeploySettings で検証（予約変数・範囲）
  D->>D: build_config(mode)
  D->>S: runtimes.list(filter=display_name)
  alt 未作成
    D->>S: runtimes.create(config)
  else 既存
    D->>S: runtimes.update(name, config)
  end
  S->>R: reasoningEngines create / patch（LRO）
  R->>R: Dockerfile からビルド → 起動 → GET / で正常性確認
  S-->>D: リソース名
```

リソースの同一性は `display_name` で判定する。同名のリソースが複数あれば、どれを更新すべきか決められないので中止する。

### 5.3 デプロイ設定（環境変数）

| 変数 | 既定値 | 渡し先 |
| --- | --- | --- |
| `GOOGLE_CLOUD_PROJECT` | 必須 | SDK クライアント |
| `AGENT_RUNTIME_LOCATION` | `us-central1` | SDK クライアント |
| `AGENT_DISPLAY_NAME` | `sample-agent` | `display_name` |
| `RUNTIME_SERVICE_ACCOUNT` | 空（未指定時は Agent Platform の既定 ID） | `service_account` |
| `RUNTIME_MIN_INSTANCES` / `RUNTIME_MAX_INSTANCES` | `0` / `1` | `min_instances` / `max_instances` |
| `RUNTIME_CPU` / `RUNTIME_MEMORY` | `1` / `2Gi` | `resource_limits` |
| `RUNTIME_CONTAINER_CONCURRENCY` | `3` | `container_concurrency`（推奨値 2×CPU+1） |
| `MCP_SERVERS_SECRET` | 空 | `env_vars.MCP_SERVERS_JSON` にシークレット参照として設定 |
| `IMAGE_URI` | 空 | `container_spec.image_uri`（image 方式のみ） |
| `ENV_NAME` | `dev` | `labels.env` |

エージェント用の変数（`AGENT_NAME`、`MODEL`、`MODEL_LOCATION`、`SESSION_BACKEND`、`MEMORY_BACKEND`、`LOG_LEVEL`）は、値があれば `env_vars` に転送する。`GOOGLE_GENAI_USE_VERTEXAI=TRUE` は常に付ける。予約変数（`GOOGLE_CLOUD_PROJECT`、`GOOGLE_CLOUD_LOCATION`、`PORT`、`K_*`、`GOOGLE_APPLICATION_CREDENTIALS`、`GOOGLE_CLOUD_AGENT_ENGINE*`）が転送対象に入った場合は中止する（REQ-DEP-07）。

`keep_alive_probe` は設定しない。設定すると CPU スロットリングが無効になり、リクエストのない時間も割り当て CPU とメモリが課金される。

## 6. インフラ（`infra/terraform/`）

| リソース | 既定 | 目的 | 要件 |
| --- | --- | --- | --- |
| API 有効化 | 有効 | aiplatform、iam、logging、monitoring、cloudtrace、cloudbuild など | — |
| `google_project_service_identity`（aiplatform） | 有効 | Agent Platform サービスエージェントを確実に作る | SEC-04 |
| ランタイム用 SA `sample-agent-runtime` | 有効 | エージェントの実行 ID | SEC-02 |
| SA へのロール | 有効 | `aiplatform.user`、`serviceusage.serviceUsageConsumer`、`logging.logWriter`、`monitoring.metricWriter`、`cloudtrace.agent` | SEC-02 |
| `deployer_members` への `iam.serviceAccountUser` | 指定時 | オーナー以外の開発者がランタイム用 SA を指定してデプロイするため | SEC-02 |
| Artifact Registry `agents` | 無効 | image 方式用。最新 3 版を残し、7 日を過ぎた版を削除するクリーンアップポリシー付き | COST-03 |
| Secret `mcp-servers` | 無効 | `MCP_SERVERS_JSON` の保管。値は `gcloud secrets versions add` で別途登録 | SEC-04, EXT-01 |
| 予算アラート | `billing_account_id` 指定時 | 50% / 90% / 100% で通知 | COST-04 |

provider には `user_project_override = true` と `billing_project` を設定する。ユーザーの ADC で Billing Budgets API などを呼ぶと、クォータプロジェクトが必要になるためである。

## 7. 拡張の方針

### 7.1 MCP 連携（REQ-EXT-01）

1. Terraform で `enable_mcp_secret = true` を適用する。
2. `gcloud secrets versions add mcp-servers --data-file=mcp_servers.json` で定義を登録する。
3. `.env` に `MCP_SERVERS_SECRET=mcp-servers` を書いて再デプロイする。

コードの変更は不要である。stdio 型の MCP サーバーはコンテナにサーバー本体を同梱する必要があるため、本仕様では Streamable HTTP 型に限った。

### 7.2 GE App 連携（REQ-EXT-02）

GE App に Agent Runtime 上の ADK エージェントを登録すると、GE App は `stream_query` 系のメソッドとセッション系のメソッドを呼ぶ。本構成はそれらを宣言済みなので、エージェント側の変更なしに登録手順へ進める見込みである。ただし、カスタムコンテナのエージェントを GE App に登録できるかは未検証であり（8 章）、登録手順・ユーザー認証（OAuth の受け渡し）・セッションの扱いは後続の仕様 `002-gemini-enterprise-app` で扱う。GE App から使う場合は会話が複数ターンになるので、`SESSION_BACKEND=managed` を前提にする。

### 7.3 そのほかの拡張

- 複数エージェント：`agents/<name>/` を追加する（[structure.md](../steering/structure.md)）。
- サブエージェント：`build_agent()` の中で `sub_agents` を組み立てる。サーバーとデプロイは `root_agent` しか見ないので変更不要である。
- A2A：`google-adk[a2a]` を追加し、コンテナ契約とは別のルートで公開する。Agent Runtime の `agent_card` 設定と合わせて後続の仕様で扱う。
- CI/CD：`make check` をそのまま CI のジョブにできる。デプロイを CI に移す場合は Workload Identity Federation を使い、キーは発行しない。

## 8. 未検証事項

公式ドキュメントとローカルでの動作確認では決着しなかった事項。デプロイ後の検証（tasks.md の T-12 以降）で確かめ、結果をここに書き込む。

| ID | 事項 | 影響 | 確認方法 |
| --- | --- | --- | --- |
| U-1 | ソースデプロイ（`image_spec`）で、ビルドにプロジェクト側の Cloud Build API が必要か | 不要なら `cloudbuild.googleapis.com` の有効化を外せる | API を無効にした状態でデプロイを試す |
| U-2 | カスタムコンテナに `GOOGLE_CLOUD_AGENT_ENGINE_ID` が注入されるか | 確認済み（2026-12-04）：`SESSION_BACKEND=managed` で、`VertexAiSessionService` と `VertexAiMemoryBankService` が使われた | 起動ログのサービスのクラス名 |
| U-3 | ランタイム用 SA を指定したとき、サービスエージェント側に追加のロール（`iam.serviceAccountTokenCreator` など）が必要か | 必要ならデプロイが権限エラーで失敗する | デプロイのエラー内容を見て Terraform に追加する |
| U-4 | `min_instances=0` のときのコールドスタート時間 | 初回応答が遅い場合、`min_instances=1` との費用差を比較する | `deploy.cli query` の所要時間を計測する |
| U-5 | カスタムコンテナのエージェントを GE App に登録できるか | 登録できない場合、GE App 連携では `adk deploy` によるマネージドデプロイを使う | 後続の仕様 002 で確認する |
| U-6 | メモリ 1Gi で起動できるか | 起動できれば既定値を下げられる（メモリの単価は低く、効果は小さい） | `RUNTIME_MEMORY=1Gi` でデプロイする |

## 9. 費用の見積もり

2026 年 11 月時点の公開情報では、Agent Runtime のコンピュートは vCPU 1 時間あたり約 0.085 USD、メモリ 1GiB 1 時間あたり約 0.009 USD で、リクエストを処理している時間だけが課金される（`keep_alive_probe` なしの場合）。価格は改定されうるので、デプロイ前に公式の料金ページで確かめる。

既定値（1 vCPU、2GiB）で、1 回 10 秒の問い合わせを 1 日 100 回行う場合、処理時間は 1 日約 0.28 時間であり、コンピュート費用は 1 日約 0.03 USD（月約 1 USD）になる。このほかに Gemini 3.5 Flash-Lite のトークン料金、ログの取り込み量に応じた Cloud Logging の料金がかかる。Artifact Registry、Secret Manager、マネージドセッションは既定で使わない。

## 10. 要件との対応

| 要件 | 設計箇所 | 確認方法 |
| --- | --- | --- |
| AGT-01〜03 | 2 章 | `tests/test_agent.py` |
| AGT-04 | 2 章 | `make web` |
| DEP-01 | 3.3 | `make docker-build` |
| DEP-02, 03 | 3.1, 3.2 | `tests/test_server.py`、`docker run` で `GET /` と `create_session` |
| DEP-04〜06 | 5 章 | `make deploy-dry-run`、デプロイ後の検証 |
| DEP-07 | 5.3 | `tests/test_deploy.py` |
| COST-01〜03 | 4 章、5.3、6 章 | `tests/test_deploy.py`、Terraform 変数の既定値 |
| COST-04 | 6 章 | `terraform plan` |
| SEC-01 | README「認証」 | 手順の確認 |
| SEC-02 | 6 章 | `terraform plan` |
| SEC-03 | 3.3 | Dockerfile の `USER` |
| SEC-04 | 6 章、7.1 | Terraform にシークレット値を書かない構成 |
| EXT-01 | 2 章、7.1 | `tests/test_agent.py::test_mcp_toolset_added_when_configured` |
| EXT-02 | 3.1、7.2 | `tests/test_server.py::test_contract_methods_exist_on_adk_app` |
| EXT-03 | structure.md | ディレクトリ構成 |
| EXT-04 | 4 章 | `tests/test_config.py` |
| EXT-05 | 4 章 | `tests/test_agent.py`、`tests/test_config.py` |
| QA-01, 02 | — | `make check` |
