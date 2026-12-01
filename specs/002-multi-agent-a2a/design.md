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
└── 04-permissions-tracing/  # 記事 4
shared/
└── expense/                 # 全記事で共通のアプリケーション
    ├── pyproject.toml / uv.lock
    ├── Dockerfile           # AGENT_ROLE で役割を切り替える
    ├── expense/
    │   ├── common/          # config、stub_model、state（保存先の切り替え）、faults、a2a_support
    │   ├── orchestrator/
    │   ├── policy_agent/
    │   ├── status_agent/
    │   └── data/            # 架空の規程と申請データ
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
| `articles/01-base-and-state/infra/` | 1 | エージェント 1 つのデプロイ、マネージドの Sessions / Memory Bank |
| `articles/02-split-unit/infra/` | 2、3 | 三つのデプロイ。必要なときだけ一時リソース（8 章） |
| `articles/04-permissions-tracing/infra/` | 4 | エージェント単位のサービスアカウント、トレース、（使えれば）Agent Gateway |

アプリケーションのコードは、記事に関係なく共通である。記事ごとの違いは、どのリソースを作るかだけにする。記事が増えて管理しにくくなったら、記事ごとのリポジトリへの分割を検討する（`articles/<フォルダ>` と、必要なら `shared/` の複製を移す）。記事の `tasks.md` は、記事ごとのタスクを持つ。

- **デプロイ**：001 の方式を継承する。同じイメージを、`AGENT_ROLE` を変えて三回デプロイする。
- **サービスアカウント**：`infra/terraform/iam.tf` を、エージェント単位の `for_each` にする。001 の `structure.md` の方針に沿う。
- **A2A の公開**：カスタムコンテナの Agent Runtime で A2A を公開し、タスクストアを差し替える方法は、未確認である（U-7）。公開できない場合は、その事実を記録し、A2A の公開に対応した方式を選ぶ。選んだ方式を ADR に残す。
- **トレース**：OpenTelemetry で Cloud Trace に送り、一つの問い合わせが複数のエージェントを通る様子を、一本のトレースで追えるか確かめる。
- **コールドスタートの連鎖**：最小インスタンス数 0 で、三つが順に起動するときの応答時間を測る。

## 10. GE App（任意、REQ-GEA）

- 他のクラウド確認がすべて終わってから、無料トライアルを開始する。開始日と解約期限を `tasks.md` に書く。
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

記事は、`zenn-content` リポジトリで、ブランチを作成してから書く。ブランチ名は `article/gcp-multi-agent-<番号>-<slug>` とする。記事に書く結果は、対応するタスクが「確認済み」になってから書く。コードへのリンクは、コミットを固定する。

## 13. 未検証事項

| ID | 事項 | 影響 | 確認方法 | 結果 |
| --- | --- | --- | --- | --- |
| U-7 | カスタムコンテナの Agent Runtime で A2A を公開する方法と、タスクストアの差し替え | 公開できない場合は、方式を選び直す | 実際にデプロイして A2A のエージェントカードを取得する | 未 |
| U-8 | DB 版（SQLite、PostgreSQL 互換）のタスクストアで、ストリーミングの再購読が別インスタンスでも動くか | 動かない場合は、`QueueManager` の永続化も要る | 二つのサーバープロセスで、一方で開始した購読をもう一方から再開する | 未 |
| U-9 | `user_id` が A2A 呼び出しを越えて伝わるか | 伝わらない場合は、メタデータの受け渡しを実装する | 専門エージェント側のセッションの `user_id` を記録する | 確認済み（ローカル。7 章） |
| U-10 | Agent Gateway が、このプロジェクトで使えるか | 使えない場合は、記事に載せない | コンソールと公式ドキュメントで確認する | 未 |
| U-11 | 個人の Google アカウントで、GE App を作成して登録できるか | 作れない場合は、GE App の確認を終える | 無料トライアルの開始画面で確認する | 未 |
| U-12 | スタブモデルの結果と、実モデルの結果が、同じ分類になるか | 異なる場合は、その項目を実モデルで確認する | 同じシナリオを両方で実行する | 未 |
| U-13 | Firestore エミュレータが、開発機で起動できるか | 起動できない場合は、SQLite で代替する | `gcloud emulators firestore start` を実行する | 未 |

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
| COST-01〜05 | 6、8、11 章 | `tests/`、`make tmp-check` |
| PUB-01〜05 | 3 章、README | `.gitignore`、公開前の確認 |
| QA-01、02 | 3 章 | `make check` |
