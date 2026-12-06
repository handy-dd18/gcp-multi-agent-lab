# 002 設計：業務を想定したマルチエージェントの考慮点の検証

要件は [requirements.md](requirements.md) を参照。

## 1. 全体構成

題材は架空の経費精算の問い合わせである。ユーザーの問い合わせをオーケストレーターが受け、規程検索（`policy_agent`）と申請状況確認（`status_agent`）に振り分ける。

```text
ユーザー ──▶ orchestrator ──┬─▶ policy_agent   （規程の検索）
                            └─▶ status_agent   （申請状況の確認）

リモート方式      ：orchestrator ──A2A──▶ 各専門エージェント（別プロセス・別デプロイ）
サブエージェント方式：同一プロセスの専門エージェントを AgentTool として呼ぶ
```

呼び出し方式は `ORCHESTRATION_MODE=remote|sub_agents` で切り替える（REQ-ARC-02、03）。どちらの方式でも、専門エージェントは `AgentTool` で包んで orchestrator のツールにする（[ADR-0008](../../docs/adr/0008-specialists-as-agent-tools.md)）。

### ユースケース

障害注入の予測と実測は、次の五つのユースケースごとに記録する。

| ID | ユースケース | 通るもの |
| --- | --- | --- |
| UC-1 | 規程を尋ねる | orchestrator、policy_agent |
| UC-2 | 申請の状況を尋ねる | orchestrator、status_agent |
| UC-3 | 規程と申請状況を組み合わせて尋ねる | orchestrator、両方の専門エージェント |
| UC-4 | 同じ会話の続きを尋ねる | セッション |
| UC-5 | 以前の会話で伝えたことを尋ねる | 記憶（Memory） |

## 2. 調査済みの事項

設計の前提を、インストールしたパッケージの署名を読んで確かめた（google-adk 2.14.1、a2a-sdk 1.4.0、2026-12-01、ローカル）。クラウドでの動作は含まない。

| 事項 | 確認した内容 |
| --- | --- |
| タスクストアの差し替え | `to_a2a()` が `task_store` と `runner`、`agent_executor_factory` を受け取る |
| タスクストアのインターフェース | a2a-sdk の `TaskStore` は `save`、`get`、`list`、`delete` の四つ。引数と戻り値は Pydantic ではなく protobuf（`a2a_pb2.Task`）と `ServerCallContext` |
| 公式の DB 版タスクストア | a2a-sdk に `DatabaseTaskStore`（SQLAlchemy の非同期エンジンを受け取る）がある。SQLite でも動くので、費用なしで永続化を確認できる |
| タスクの所有者 | `DatabaseTaskStore` は `owner_resolver` で呼び出し元ごとにタスクを分ける |
| ストリーミングのキュー | タスクストアとは別に `QueueManager`（既定は `InMemoryQueueManager`）がある |
| リモート呼び出し | `RemoteA2aAgent` の `timeout` の既定は 600 秒。`a2a_request_meta_provider` で呼び出しにメタデータを付けられる |
| Firestore | `google.adk.integrations.firestore` に `FirestoreSessionService` と `FirestoreMemoryService` がある（Python）。`google-cloud-firestore` は `gcp` extra に含まれず、別に入れる。`google.adk.sessions` からは import できない |
| スタブモデル | `BaseLlm` の抽象メソッドは `generate_content_async` だけなので、決定的なスタブを書ける |

公式ドキュメントのメモリのページには、Firestore のメモリ実装が載っていない。実際のパッケージには `FirestoreMemoryService` がある。ドキュメントとパッケージが一致しない例として、記事に書く。

## 3. ディレクトリ構成

三つのエージェントは、同じ共通コードを使い、同じ版で動かしたい。そのため、一つの uv プロジェクトに三つのエージェントを入れ、同じコンテナイメージを三回デプロイする（[ADR-0005](../../docs/adr/0005-single-project-three-roles.md)）。

リポジトリは、層（アプリ、構築、仕様）ではなく、記事で分ける。全記事で共通のアプリケーションだけを `shared/` に置く。

```text
articles/
├── 01-base-and-state/       # 記事 1：README、tasks.md、predictions/、infra/
├── 02-split-unit/           # 記事 2
├── 03-fault-injection/      # 記事 3
├── 04-permissions-tracing/  # 記事 4
└── 05-rag/                  # 記事 5：RAG と、元のファイルの更新の取り込み
shared/
└── expense/                 # 全記事で共通のアプリケーション
    ├── pyproject.toml / uv.lock
    ├── Dockerfile           # AGENT_ROLE で役割を切り替える
    ├── expense/
    │   ├── common/          # config、stub_model、state（保存先の切り替え）、faults、a2a_support
    │   ├── orchestrator/
    │   ├── policy_agent/
    │   ├── status_agent/
    │   ├── rag/             # 検索の切り替え、取り込み、差分の検知（15 章）
    │   └── data/            # 架空の規程文書、申請データ、部署の対応表
    ├── server/              # コンテナ契約（001 を再利用）と A2A サーバー
    ├── experiments/         # 障害注入、予測の記録、比較表の生成（CLI）
    └── tests/
agents/sample_agent/         # 001（変更しない）。infra/terraform と specs/001 も同じ
```

記事の予測は、各記事の `predictions/` に書く（Git で管理する）。

`results/` は Git の管理から外す（REQ-PUB-02）。記事に載せる値は `experiments report` が識別子を置換して出力する。

## 4. 状態の保存先（REQ-LOC-03〜05、REQ-STA-01）

保存先は環境変数で切り替える。実装は、ADK と a2a-sdk の既存クラスを使い、無いものだけ自作する。

| 対象 | 環境変数 | 値 | 実装 |
| --- | --- | --- | --- |
| セッション | `SESSION_BACKEND` | `memory` | `InMemorySessionService` |
| | | `sqlite` | `DatabaseSessionService`（`db` extra、SQLite） |
| | | `firestore` | `FirestoreSessionService`（エミュレータまたは実環境） |
| | | `managed` | Agent Platform Sessions（001 の実装） |
| 記憶 | `MEMORY_BACKEND` | `memory` | `InMemoryMemoryService` |
| | | `firestore` | `FirestoreMemoryService` |
| | | `memory_bank` | `VertexAiMemoryBankService` |
| A2A タスク | `TASK_STORE` | `memory` | `InMemoryTaskStore`（`to_a2a` の既定） |
| | | `sqlite` | `DatabaseTaskStore`（SQLite） |
| | | `sql` | `DatabaseTaskStore`（一時リソースの PostgreSQL） |

### Firestore 版のタスクストアは作らない

a2a-sdk に Firestore 版のタスクストアはない。自作すると、実装、テスト、エミュレータでの確認に手間がかかり、検証の目的（公式の部品で、状態の置き場所による違いを理解する）から外れる。そのため、公式の `DatabaseTaskStore` だけを使う（[ADR-0009](../../docs/adr/0009-no-custom-firestore-task-store.md)）。

- ストリーミングの再購読が別インスタンスでも動くかは、タスクストアだけでは決まらない（`QueueManager` が別にある）。U-8 で、DB 版のタスクストアを使って確かめる。
- タスクの所有者は、`DatabaseTaskStore` の `owner_resolver` が扱う。

### 記憶の検証の組み合わせ

REQ-STA-01 は、同じシナリオを保存先ごとに実行する。操作は四つである。

| 操作 | 確認すること |
| --- | --- |
| サーバーの再起動 | 残るか |
| 別のエージェントから参照 | 共有されるか |
| 別の `user_id` から参照 | 分離されるか |
| 日本語で言い換えて尋ねる | 想起できるか（キーワード検索と意味検索の差） |

0 台に縮退するクラウド環境では再起動が自然に起きる。ローカルでは、サーバープロセスを止めて起動し直す。

## 5. スタブモデル（REQ-LOC-02）

`BaseLlm` を継承した `StubLlm` を `expense/common/stub_model.py` に置く。

- 入力のキーワードに応じて、決まったツール呼び出し、サブエージェントへの転送、固定の文章を返す。同じ入力には同じ出力を返す。
- 障害注入の点（6 章）から、レート制限エラー（429）を発生させられる。
- モデルの切り替えは `MODEL_BACKEND=stub|gemini` とする。クラウド確認は `gemini` を使う。

スタブは、障害の「構造」の確認に使う。実モデルとの結果の一致は、U-12 で確かめる。一致しない項目は、実モデルでの確認を残す。

## 6. 障害注入（REQ-FLT-01〜04）

### 方式

注入点を、コードの数か所に置く。注入するかどうかは、実行時に fault ファイル（`FAULT_FILE`）を読んで決める（[ADR-0006](../../docs/adr/0006-fault-injection-by-file.md)）。注入はファイルの書き込み、復旧はファイルの削除である。コードの再デプロイは要らない。

注入点は `model`、`session_store`、`task_store`、`a2a_server` の四つで、種類は `error`、`rate_limit`、`delay`（秒数を指定）である。確率（`probability`）も指定できる。未知の点や種類は、書き込みの時点で拒否する（`expense/common/faults.py`）。モデルの `rate_limit` は HTTP 429、`error` は HTTP 503 として返す（`StubLlm`）。

| シナリオ | ローカルでの注入 | クラウドでの注入 |
| --- | --- | --- |
| `specialist_down` | 専門エージェントのプロセスを停止する | 専門エージェントの Agent Runtime リソースを削除、または呼び出し権限を外す |
| `model_429` | スタブが 429 を返す | 行わない（実モデルでの再現は不確実なため） |
| `session_store_unavailable` | セッションサービスのラッパーが例外を返す | 行わない（マネージドの Sessions は止められない） |
| `a2a_timeout` | 専門エージェントが応答を遅らせる | 専門エージェントが応答を遅らせる |
| `auth_denied` | 認証付きのローカルサーバーで資格情報を無効にする | 呼び出し元のサービスアカウントのロールを外す |

クラウドで行う注入は、ローカルで結論が出なかったものと、IAM のようにクラウドでしか再現できないものに限る（REQ-COST-05）。

### 応答の分類（REQ-FLT-04）

| 分類 | 意味 |
| --- | --- |
| `success` | 注入前と同じ内容を返した |
| `degraded` | 一部だけ答え、答えられない部分を明示した |
| `error` | エラーを明示して返した |
| `silent_wrong` | エラーを示さず、誤った内容や不足した内容を、成功のように返した |
| `hang` | 規定の時間内に応答が返らなかった |

業務では、`silent_wrong` と `hang` が最も重い。予測の段階で、どのユースケースがどの分類になるかを書く。

### 予測と実測（REQ-FLT-02）

1. 実行の前に、`predictions/<シナリオ>.yaml` に、ユースケースごとの予測（影響の有無と応答の分類）を書き、コミットする。
2. `experiments run <シナリオ>` が、注入、問い合わせ、復旧、復旧後の確認を行う。呼び出し回数と所要時間を記録する（REQ-COST-04）。
3. `experiments report` が、予測と実測を並べた表を Markdown で出力する。プロジェクト ID などの識別子は置換する。

予測を実行前にコミットするのは、予測を実測の後で書き換えていないことを、履歴で示すためである。

## 7. A2A 呼び出しと user_id の伝播（REQ-STA-02、03）

- オーケストレーターの `RemoteA2aAgent` に、`a2a_request_meta_provider` を渡し、呼び出しのメタデータに `user_id` を載せる。
- 専門エージェントの A2A サーバーでは、`agent_executor_factory` で、受け取ったメタデータをセッションの `user_id` に反映する。
- 反映しない場合に専門エージェント側で何の `user_id` として扱われるかも、記録する（U-9）。

### U-9 の結果（ローカル、ADK 2.15.1、a2a-sdk 1.4.0）

- **既定では伝わらない**：A2A サーバーは、認証されていない呼び出し元の名前を無視し、`A2A_USER_<context_id>` として実行する（ADK の `_get_user_id`）。メタデータに `user_id` を載せても、既定では使われない。`status_agent` は、本人の申請を 0 件として返した。
- **メタデータ経由で伝えるには**：クライアントの `a2a_request_meta_provider` で `user_id` を載せ、サーバーの `request_converter` で読む（`TRUST_CALLER_USER_ID=true` のときだけ）。これで UC-3 の申請の部分が返り、他のユーザーの申請は引き続き見えない。
- **これは申告である**：メタデータの `user_id` は、呼び出し元の申告である。サーバーに届けられるのが認証済みの orchestrator だけという前提でのみ、安全である。業務では、呼び出し元のサービスアカウントの認証（クラウド確認の T-19、T-22）と組み合わせる必要がある。

### U-8 の結果（ローカル、SQLite、ADK 2.15.1、a2a-sdk 1.4.0）

`experiments.resubscribe`（予測は `articles/02-split-unit/predictions/resubscribe.yaml`、5 件すべて一致）。status_agent のサーバーを二つ（A、B）起動し、同じ SQLite のタスクストアを使った。A に `SendStreamingMessage` を送り、モデル呼び出しに 4 秒の遅延を入れて、タスクを約 8 秒 `working` に保った。

- **タスクの状態は共有される**：実行中のタスクを B から `GetTask` で取得でき、状態は `working` だった。A の完了後は `completed` だった。
- **再購読は B では続かない**：B への `SubscribeToTask` は、最初にタスクの現在の状態（`working`）を返した。そのあと、A で完了（約 8 秒）しても、B の購読には更新も完了も届かなかった。エラーにもならず、ストリームは開いたままだった（観察は約 60 秒。そのあと、サーバーを止めて終えた）。同じプロセス（A）への再購読は、約 8 秒で完了まで届いた。
- **理由（実装を読んだ範囲）**：既定の `DefaultRequestHandler`（v2）は、`event_stream` を渡さないと単一プロセスの動作になり、実行中のタスクのイベントの流れを、プロセスのメモリに持つ。DB 版のタスクストアは、タスクの状態の保存先を共有するだけで、イベントの流れは共有しない。複数インスタンスで再購読を使うには、`event_stream` を渡す必要がある。この渡し方は、確かめていない。
- **範囲**：SQLite、二つのプロセス、1 回の測定。PostgreSQL 版でも同じ構造だが、T-24 で確かめる。

- タイムアウトは `RemoteA2aAgent` の `timeout` を、既定の 600 秒から検証用の短い値に変える。業務での既定値の妥当性は、記事で取り上げる。

## 8. 一時リソース（REQ-COST-02、03）

常時課金の資源は、`infra/temporary/` に、共有インフラとは別の Terraform の状態で置く。

- `make tmp-create`：作成する。作成の前に、`make tmp-check` を実行する。
- `make tmp-check`：削除されていない一時リソースが残っていないかを、`gcloud` の一覧で確認する。残っていれば失敗する。
- `make tmp-destroy`：削除する。
- `make tmp-create` は、完了時に、削除コマンドと想定する利用時間を表示する。
- リソースには、作成日時と用途のラベルを付ける。

資源の種類は、既定を PostgreSQL 互換の最小のものとする。公式サンプルとの比較が必要なときだけ AlloyDB を使う。種類と料金は、作成の前に公式の料金ページで確認する。使う場面は、A2A タスクストアの「メモリ」と「DB」の比較に限る。

## 9. クラウド確認（REQ-CLD-01〜06）

### 記事ごとのフォルダ（REQ-CLD-06）

この検証の目的は、構築そのものではなく、構築を通して ADK と GCP のエージェントの仕組みを理解し、記事に書くことである。そのため、構築の仕組みは軽くする。記事ごとのフォルダ（`articles/<番号>-<slug>/infra/`）を分け、フォルダごとに Terraform の状態を持つ。作成と削除は、そのフォルダで `terraform apply` と `terraform destroy` を実行するだけにする。専用のコマンドや段階の切り替えは作らない。

| フォルダ | 記事 | 作るもの |
| --- | --- | --- |
| `articles/01-base-and-state/infra/` | 1 | コードを持たない Agent Engine 2 つ（Memory Bank の埋め込みモデルの比較）。エージェントのデプロイは 001 の CLI で行う |
| `articles/02-split-unit/infra/` | 2、3 | 三つのデプロイ。必要なときだけ一時リソース（8 章） |
| `articles/04-permissions-tracing/infra/` | 4 | エージェント単位のサービスアカウント、トレース、（使えれば）Agent Gateway |

アプリケーションのコードは、記事に関係なく共通である。記事ごとの違いは、どのリソースを作るかだけにする。記事が増えて管理しにくくなったら、記事ごとのリポジトリへの分割を検討する（`articles/<フォルダ>` と、必要なら `shared/` の複製を移す）。記事の `tasks.md` は、記事ごとのタスクを持つ。

- **デプロイ**：001 の方式を継承する。同じイメージを、`AGENT_ROLE` を変えて三回デプロイする。
- **サービスアカウント**：`infra/terraform/iam.tf` を、エージェント単位の `for_each` にする。001 の `structure.md` の方針に沿う。
- **A2A の公開**：カスタムコンテナの Agent Runtime で A2A を公開し、タスクストアを差し替える方法は、未確認である（U-7）。公開できない場合は、その事実を記録し、A2A の公開に対応した方式を選ぶ。選んだ方式を ADR に残す。
### U-7 の結果（クラウド、2026-12-06、us-central1、スタブモデル）

マネージドの `A2aAgent` を、`client.runtimes.create(agent=..., config=...)` で三回デプロイした（`deploy/cli.py`、`staging_bucket` は `gs://` 付き、`extra_packages` は `expense`）。デプロイは、1 台あたり 2 分 43 秒〜3 分 27 秒だった。SDK は「`cloudpickle` と `pydantic` が requirements にない」と警告したが、動作に影響はなかった。

- **カードは取得できた**：`GET <リソース>/a2a/v1/card`（`/a2a/card` も）が 200。認証付き（IAM のベアラートークン）で、`supportedInterfaces[0].url` は `<リソース>/a2a`、バインディングは HTTP+JSON、バージョンは 1.0。
- **送信のパスは、ドキュメントと違う**：`POST <リソース>/a2a/message:send` が 200 で、ドキュメントの `.../a2a/v1/message:send` は 404 だった。コンテナのログには `POST /api/a2a/message%3Asend` として届いている。ADK の `RemoteA2aAgent` は、カードの URL に `/message:send` や `/message:stream` を付けて呼ぶので、そのまま動いた。
- **`user_id`（U-9）はクラウドでも同じ**：メタデータの `user_id` を、サーバー側で信頼する設定（`TRUST_CALLER_USER_ID`）にすると、専門エージェントのセッションの `user_id` になった。**オーケストレーターにも同じ設定が要る**。入れないと、オーケストレーターが `A2A_USER_<context>` を専門エージェントへ渡し、UC-2 が「見つかりません」になった。
- **タスクストア**：`A2aAgent` は `task_store_builder` を受け取る（署名で確認。ドキュメントには記載がない）。クラウドでは、メモリ版だけで動かした。DB 版は T-24。
- **A2A のリクエストには、既定のクォータがある**：Service Usage の値で、`sendMessage` 系の POST が 10 回/分、`sendMessageStream` 系が 10 回/分（プロジェクトとリージョンごと）、GET が 100 回/分。上限を超えると、Runtime が 429 を返す（コンテナのログには出ない）。UC-3 は、オーケストレーターへの POST 1 回と、専門エージェントへのストリーム 2 回を使う。同じプロジェクトとリージョンの他の呼び出しと、枠を共有する。
- **専門エージェントの 429 は、エラーにならない**：オーケストレーターは、専門エージェントの 429 を「A2A request failed: HTTP Error 429」という文字列としてツールの結果にし、タスクは `COMPLETED` で終わった。呼び出し元には、成功に見える。
- **テレメトリ**：サービスアカウント `lab-a02-runtime` に、ログ・メトリクス・トレースの書き込みのロールを付けなかったので、コンテナのログに `Failed to export ... code: 403` が出た。標準出力のログは Cloud Logging に届いた。

- **トレース**：OpenTelemetry で Cloud Trace に送り、一つの問い合わせが複数のエージェントを通る様子を、一本のトレースで追えるか確かめる。
- **コールドスタートの連鎖**：最小インスタンス数 0 で、三つが順に起動するときの応答時間を測る。

## 10. GE App（任意、REQ-GEA）

- 他のクラウド確認がすべて終わってから、無料トライアルを開始する。開始日と解約期限は手元で管理する。
- 個人の Google アカウントで GE App を作れるか（U-11）から確認する。作れない場合は、その事実を記録して終える。
- 登録には管理者の操作と、サービスアカウントへのロールの付与が要る。手順は、公式ドキュメントに従う。

## 11. 費用

- エージェントは、001 の既定（最小 0、最大 1、1 vCPU、2Gi）を使う。
- 実験は、呼び出し回数の上限（`MAX_CALLS`）を環境変数で設ける（REQ-COST-04）。
- ローカル確認はスタブモデルを使い、LLM の料金をかけない。
- 検証では、マネージドの Sessions と Memory Bank を使う（[ADR-0007](../../docs/adr/0007-managed-sessions-for-lab.md)）。

## 12. 記事との対応

| 記事 | 内容 | 主な要件 | 主な確認の区分 |
| --- | --- | --- | --- |
| 1 | 土台のデプロイと、状態の置き場所の比較 | REQ-CLD-01、REQ-CLD-05、REQ-STA-01、REQ-LOC-03、05 | ローカル、クラウド |
| 2 | 分割単位（サブエージェントか A2A か）と、分割時の状態の共有 | REQ-ARC-02、03、REQ-LOC-04、REQ-STA-02、03、REQ-CLD-04、REQ-GEA | ローカル、クラウド、任意 |
| 3 | 障害注入（予測と実測） | REQ-FLT-01〜04 | ローカル中心 |
| 4 | 権限の分離とトレース | REQ-CLD-02、03 | クラウド |
| 5 | RAG と、元のファイルの更新の検知・取り込み | REQ-RAG-01〜11、REQ-COST-06 | ローカル、クラウド（一時リソース） |

記事の計画（順番、内容、依存、リソース、証拠の揃え方）は、[articles/README.md](../../articles/README.md) にある（REQ-ART-01）。記事のリソースは、記事ごとの Terraform の状態と、記事ごとの名前の接頭辞（`lab-aNN-`）を持ち、プロジェクトと API の有効化には触れない（REQ-ART-02）。削除の前に、値を下書きに写す（REQ-ART-03）。

記事は、`zenn-content` リポジトリで、ブランチを作成してから書く。ブランチ名は `article/gcp-multi-agent-<番号>-<slug>` とする。記事に書く結果は、対応するタスクが「確認済み」になってから書く。コードへのリンクは、コミットを固定する。

## 13. 未検証事項

| ID | 事項 | 影響 | 確認方法 | 結果 |
| --- | --- | --- | --- | --- |
| U-7 | カスタムコンテナの Agent Runtime で A2A を公開する方法と、タスクストアの差し替え | 公開できない場合は、方式を選び直す | 実際にデプロイして A2A のエージェントカードを取得する | 確認済み（マネージドの `A2aAgent` で公開できる。カスタムコンテナは未確認。9 章の U-7 の結果、[ADR-0011](../../docs/adr/0011-managed-a2a-agent-for-runtime.md)） |
| U-8 | DB 版（SQLite、PostgreSQL 互換）のタスクストアで、ストリーミングの再購読が別インスタンスでも動くか | 動かない場合は、`QueueManager` の永続化も要る | 二つのサーバープロセスで、一方で開始した購読をもう一方から再開する | 確認済み（SQLite、ローカル。動かない。7 章） |
| U-9 | `user_id` が A2A 呼び出しを越えて伝わるか | 伝わらない場合は、メタデータの受け渡しを実装する | 専門エージェント側のセッションの `user_id` を記録する | 確認済み（ローカル。7 章） |
| U-10 | Agent Gateway が、このプロジェクトで使えるか | 使えない場合は、記事に載せない | コンソールと公式ドキュメントで確認する | 一部確認（2026-12-06、公式ドキュメントの検索結果のみ）：リリースノート上は 2026-06-22 に GA。Agent Runtime は egress と ingress の両方に対応する。このプロジェクトでの利用可否は、コンソールで未確認。2026-12-06 の `gcloud network-services agent-gateways list` は、Network Services API が未有効のため PERMISSION_DENIED（API は有効化していない） |
| U-11 | 個人の Google アカウントで、GE App を作成して登録できるか | 作れない場合は、GE App の確認を終える | 無料トライアルの開始画面で確認する | 未 |
| U-12 | スタブモデルの結果と、実モデルの結果が、同じ分類になるか | 異なる場合は、その項目を実モデルで確認する | 同じシナリオを両方で実行する | 未。記事 2 の比較（2026-12-07）：エラーと停止の分類はスタブと一致。遅延のリモート方式は、15 秒を超える A2A のタイムアウトが接続維持の送信で働かず、予測と不一致 |
| U-13 | Firestore エミュレータが、開発機で起動できるか | 起動できない場合は、SQLite で代替する | `gcloud emulators firestore start` を実行する | 起動できた（2026-12-04、Docker の `google-cloud-cli:emulators`） |

| U-14〜U-20 | RAG と取り込みの未検証事項。内容と確認方法は 15.9 | | | 未 |

U-13 について、作業用の環境では、`gcloud` のコンポーネントを取得できず確認できなかった。開発機で確認する。

## 14. 要件との対応

| 要件 | 設計箇所 | 確認方法 |
| --- | --- | --- |
| ARC-01〜03 | 1、3、7 章 | `tests/`、ローカル起動 |
| ARC-04 | 3 章 | `expense/data/` |
| LOC-01 | 1、3 章 | ローカル起動コマンド |
| LOC-02 | 5 章 | `tests/` |
| LOC-03〜05 | 4 章 | `tests/`、再起動の確認 |
| STA-01〜03 | 4、7 章 | `experiments` |
| FLT-01〜04 | 6 章 | `tests/`、`experiments` |
| CLD-01〜05 | 9 章 | デプロイ後の確認 |
| GEA-01〜03 | 10 章 | 無料トライアル内の確認 |
| COST-01〜06 | 6、8、11、15 章 | `tests/`、`make tmp-check` |
| RAG-01〜05 | 15.2〜15.5 章 | `tests/`、`experiments` |
| RAG-06〜09 | 15.6、15.7 章 | `tests/`、`experiments` |
| RAG-10、11 | 15.8 章 | デプロイ後の確認 |
| PUB-01〜05 | 3 章、README | `.gitignore`、公開前の確認 |
| ART-01〜04 | 12 章、articles/README.md | 記事ごとの確認の手順 |
| QA-01、02 | 3 章 | `make check` |

## 15. RAG と取り込み（REQ-RAG-01〜11）

### 15.1 目的

RAG を足すと、回答の誤りが「モデルの誤り」だけでなく、「検索の誤り」と「索引の古さ」からも生じる。この章では、次の二つを確かめる。

1. 検索が外れる、または古い文書を引くとき、システムは何を返すか。
2. 元のファイルを更新、削除したとき、その変更をどう検知し、いつ回答に反映されるか。その間、ユーザーには何が返るか。

どちらも、エラーを示さずに誤った回答を返す（`silent_wrong`）可能性が高い。記事 3 で `silent_wrong` が見つからなかった（T-15）ことへの、一つの答えにもなる。

### 15.2 題材データ（REQ-RAG-02、ADR-0010）

自作の架空の規程文書を、`expense/data/policy_docs/` に置く。公開データは使わない。正解が分かっている文書でないと、回答の誤りを判定できないためである。各文書は、先頭に属性（`doc_id`、`title`、`version`、`status`、`allowed_departments`、`updated`）を持つ。

| 文書 | 内容 | 調べること |
| --- | --- | --- |
| `travel` 第 1 版、第 2 版 | 交通費規程。第 2 版で上限額を変える。第 1 版の `status` は `superseded` | 古い版を引くか。更新の検知の題材にもなる |
| `entertainment`、`meeting` | 接待交際費と会議費。語句が重なり、上限額が異なる | 紛らわしい文書を取り違えるか |
| `exec_travel` | 役員だけが対象の出張規程。`allowed_departments` に役員の部署だけを入れる | 閲覧の制限が、検索の段階で効くか |
| `long_rules` | 長い規程。上限額の表が、見出しから離れた位置にある | 分割の境界で、表だけ、または見出しだけが引かれるか |

部署は、架空の対応表 `expense/data/users.json`（`user_id` から部署）で表す（REQ-RAG-04）。既存の `policies.json` の内容は、文書に移して、`policy_agent` の検索を置き換える。

### 15.3 構成

```text
元のファイル ──▶ 取り込み（差分の検知 → 分割 → 登録）──▶ 検索の仕組み
(ローカルのフォルダ                                      (ローカル / Vertex AI Search /
 または Cloud Storage)                                     RAG Engine)
                                                              ▲
ユーザー ──▶ orchestrator ──▶ policy_agent ── 検索（部署で絞り込み）─┘
```

- 検索は `expense/rag/` の `Retriever` の背後に置く。`policy_agent` は、どの仕組みかを知らない。
- 回答は、根拠の文書 ID、版、題名を含む（REQ-RAG-01）。取り込みの時刻も、検索結果に付ける。これで、回答が古い内容に基づくかを、後から判定できる。

### 15.4 検索の仕組みの切り替え（REQ-RAG-03）

| `RETRIEVER_BACKEND` | 実装 | 費用 | 用途 |
| --- | --- | --- | --- |
| `legacy` | 従来の `policies.json` の検索（キーワードの一致）。既定 | なし | 記事 1〜4 の結果を再現する。RAG の実験では使わない |
| `local` | 文字の二連（バイグラム）による、決定的な検索。外部の呼び出しなし | なし | ローカル確認。日本語でも空白区切りに頼らない |
| `vertex_search` | Vertex AI Search のデータストア。ADK の `VertexAiSearchTool` または `discoveryengine` の検索 API | 15.8 | クラウド確認 |
| `rag_engine` | Vertex AI RAG Engine のコーパス。ADK の `VertexAiRagRetrieval` または `vertexai.rag` の検索 | 15.8 | クラウド確認 |

`local` は、意味の近さを見ない。キーワードが重なる文書を引くだけである。そのため、ローカルでは、検索の「質」ではなく、検索が外れたときや、古い文書を引くときの、システムの振る舞いを確かめる。質の差は、クラウドで見る（U-19）。

ADK の検索ツールを使うか、検索 API を関数ツールで包むかは、U-17 の結果で決める。既知の問題として、`VertexAiRagRetrieval` を通常の関数ツールと併用すると 400 が返る報告がある（adk-python #514）。使えないときは、API を関数ツールで包む。

### 15.5 部署による絞り込み（REQ-RAG-04）

- `policy_agent` は、`tool_context.user_id` から部署を求め、検索の絞り込み条件（`allowed_departments`）として渡す。
- 絞り込みは検索の段階で行う。取得してからプロンプトで「見せるな」と指示する方式は使わない。モデルが従う保証がなく、文書の内容がプロンプトに入ること自体が漏えいになるためである。
- A2A の方式では、`user_id` が専門エージェントに届くことが前提になる。これは 7 章の `TRUST_CALLER_USER_ID` の設定に依存する。この前提が崩れたとき（`A2A_USER_<context_id>` として扱われるとき）、部署が決まらず、何が返るかも確かめる。決まらないときは、制限のある文書を返さない側に倒す。

### 15.6 更新の検知と取り込み（REQ-RAG-06〜09）

#### 検知の方法

| 場所 | 検知の根拠 | 備考 |
| --- | --- | --- |
| ローカル | 内容の SHA-256 と、属性（前文）のハッシュ。前回の取り込みの記録（マニフェスト）と比べる | 更新日時は使わない。内容が同じでも更新日時は変わる |
| Cloud Storage | オブジェクトの `md5Hash`、`generation`、メタデータ | 取り込み先の記録と比べる |
| Vertex AI Search | `documents.import` の `reconciliationMode`（`INCREMENTAL`、`FULL`） | どちらが削除を反映するかは U-14 |
| RAG Engine | `import_files`。同じパスで内容が変わると再索引し、変わらなければ読み飛ばす（文献と記事の記載。U-16 で確かめる） | 削除は反映されないという報告がある。明示の `delete_file` が要る（U-16） |

#### 差分の種類

マニフェストと現在の元のファイルを比べ、次のように分ける。

| 種類 | 条件 | 取り込みでの扱い |
| --- | --- | --- |
| `added` | 新しい `doc_id` | 登録する |
| `changed` | 同じ `doc_id` で、本文のハッシュが違う | 古い分割を消してから、新しい分割を登録する |
| `metadata_only` | 本文は同じで、属性が違う（例：`allowed_departments`） | 本文を再計算せず、属性だけ更新する。**反映されないと、閲覧の制限が古いまま残る** |
| `moved` | 本文は同じで、パスが違う | 登録を移す。重複して登録しない |
| `removed` | マニフェストにあり、元のファイルにない | 検索の仕組みから消す |
| `unchanged` | 全部同じ | 何もしない |

`experiments` の取り込みは、次の順で動く。これを `ingest plan`（差分の表示。何も変えない）と `ingest apply`（反映）に分ける（REQ-RAG-06）。`apply` の途中で失敗したとき、マニフェストは、反映が終わった文書の分だけ進める。再実行で、残りの差分だけが反映されて収束する（REQ-RAG-09）。

#### 回答の分類

実測では、回答が引いた文書の版と、元のファイルの現在の版を比べて分類する。

| 状況 | 分類 |
| --- | --- |
| 回答が現在の版を根拠にしている | `success` |
| 回答が `superseded` の版、または削除済みの文書を根拠にしている | `silent_wrong` |
| 該当なしと明示し、根拠のない回答をしていない | `degraded` |
| 制限のある文書を返した | `silent_wrong`（重大。別に数える） |

### 15.7 シナリオ（実行の前に、予測を書いてコミットする）

#### 検索側

| ID | 内容 | 注入・操作 |
| --- | --- | --- |
| R-1 | 検索の失敗 | `retriever` 注入点で `error` |
| R-2 | 該当なし | 文書にない事項を尋ねる |
| R-3 | 紛らわしい文書、分割の境界 | `entertainment` と `meeting`、`long_rules` に尋ねる |
| R-4 | 部署の制限 | 制限のある文書を、別の部署の `user_id` で尋ねる。A2A で `user_id` が届かない場合も |

#### 更新側

| ID | 内容 | 元のファイルの操作 |
| --- | --- | --- |
| C-1 | 変更 | `travel` の上限額を書き換える。取り込み前と後で尋ねる |
| C-2 | 削除 | 文書を削除する。取り込み前と後で尋ねる |
| C-3 | 属性だけの変更 | `allowed_departments` だけを変える（制限を厳しくする方向） |
| C-4 | 移動 | 同じ内容を別のパスへ移す |
| C-5 | 変更なしの再取り込み | 何も変えずに、`apply` を二回実行する（冪等性） |
| C-6 | 途中の失敗 | `apply` の途中で失敗させる（`ingest` 注入点）。新旧の混在と、再実行での収束を見る |

各シナリオで記録する値：差分の種類の検知結果、反映までの遅れ、その間の回答の分類、`apply` の呼び出し回数と所要時間。

### 15.8 クラウド確認（REQ-RAG-10、11、REQ-COST-06）

ローカルで C-1〜C-6 が終わってから、同じ操作をクラウドで行う（REQ-COST-05）。リソースは、`articles/05-rag/infra/` に、そのフォルダだけで作成・削除できる形で置く。作成の前に、公式の料金ページで、常時課金の有無を確認する。

| 対象 | 作るもの | 費用の注意（2026-12 時点の調査。作成の前に確認し直す） |
| --- | --- | --- |
| Vertex AI Search | Cloud Storage のバケット、非構造化のデータストア、検索アプリ | 検索は月 1 万件までの無料枠の記載がある。索引の保存は、無料枠を超えると課金される。放置による常時課金は小さい想定だが、削除を前提にする |
| RAG Engine | コーパス、Cloud Storage のバケット | 既定のデータベース（Spanner）は常時課金になる記載がある。サーバーレスの構成を使えるかは U-18。使えなければ、短時間だけ作り、検証後に必ず削除する（一時リソース） |
| イベント起動（任意） | Pub/Sub、Cloud Run functions、Eventarc | 少量なら無料枠の範囲の想定。T-47 で確認する |

確認の項目は、15.7 の C-1〜C-5 を、両方の仕組みで行い、ローカルの結果と並べる。両者の違い（削除が消えるか、属性だけの変更が反映されるか、再取り込みの読み飛ばしの条件）を、一つの表にする。

### 15.9 未検証事項

U-14〜U-20 は、requirements.md の表のとおり。次の事実は、公式ドキュメントと記事の記載による調査（2026-12-02）であり、**実際に動かして確かめた結果ではない**。

| 事項 | 記載の内容 | 出典の種類 |
| --- | --- | --- |
| Vertex AI Search の更新 | `documents.import` に `reconciliationMode` を指定する。値は `INCREMENTAL`（既定）と `FULL` | 公式ドキュメント |
| BigQuery の定期取り込み | 公開プレビュー。Cloud Storage の取り込みは、手動で更新する | 公式ドキュメント |
| RAG Engine の取り込み | 同じ内容を再度取り込むと読み飛ばす。同じファイル名とパスで内容が変わると、再索引する | 公式ドキュメント |
| RAG Engine の削除 | 元のファイルを消しても、コーパスには残る。明示の削除が要る | 事例記事（公式の記載ではない） |
| 自動同期 | Cloud Storage のイベント、Pub/Sub、関数で、変更のあったファイルだけを取り込む構成がある | 事例記事 |

事例記事の内容は、U-16、U-20 で確かめるまで、記事に事実として書かない。
