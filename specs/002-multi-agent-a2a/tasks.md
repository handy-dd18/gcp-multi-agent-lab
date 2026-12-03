# 002 タスク

共通のタスクだけを、ここに置く。記事ごとのタスクは、`articles/` の各フォルダの `tasks.md` にある（番号は共通）。

| 記事 | タスクの場所 | タスク |
| --- | --- | --- |
| 1 | [articles/01-base-and-state/tasks.md](../../articles/01-base-and-state/tasks.md) | T-12、13、18、20、30、34 |
| 2 | [articles/02-split-unit/tasks.md](../../articles/02-split-unit/tasks.md) | T-14、16、19、21、24、25、27〜29、31 |
| 3 | [articles/03-fault-injection/tasks.md](../../articles/03-fault-injection/tasks.md) | T-15、17、32 |
| 4 | [articles/04-permissions-tracing/tasks.md](../../articles/04-permissions-tracing/tasks.md) | T-22、23、26、33 |
| 5 | [articles/05-rag/tasks.md](../../articles/05-rag/tasks.md) | T-39〜T-49 |

順序は、費用の少ないものから並べる。ローカル確認が終わってから、同じ項目のクラウド確認に進む（REQ-COST-05）。T-27〜29（GE App）は、他のクラウド確認がすべて終わってから始める。

- [ ] T-01 `shared/expense` の uv プロジェクトと、共通コードの骨組みを作る（ARC-01、QA-02）
  - 完了条件：`make check` が通る
  - 状況：`make lint test` は成功（両プロジェクト）。`terraform validate` は作業環境に Terraform がないため未実行。開発機で `make check` を確認してからチェックする
- [x] T-02 架空の規程と申請データを作る（ARC-04）
  - 完了条件：`expense/data/` に、規程が数件、申請が数件ある。識別子を含まない
- [x] T-03 `StubLlm` を実装する（LOC-02）
  - 完了条件：同じ入力に同じ出力を返すテストが通る。429 を返せる
- [x] T-04 `faults.py` を実装する（FLT-01、03）
  - 完了条件：`FAULT_FILE` が未設定のとき何もしないテストと、書き込み・削除で注入・復旧するテストが通る
  - 注入点は `model`、`session_store`、`task_store`、`a2a_server` の四つ。種類は `error`、`rate_limit`、`delay`
- [x] T-05 policy_agent と status_agent を実装する（ARC-01）
  - 完了条件：スタブモデルで、それぞれ UC-1、UC-2 に答えるテストが通る
- [x] T-06 orchestrator を、サブエージェント方式で実装する（ARC-03）
  - 完了条件：スタブモデルで、UC-1〜3 に答えるテストが通る
- [x] T-07 専門エージェントを A2A サーバーとして公開し、orchestrator をリモート方式にする（ARC-02、LOC-01）
  - 完了条件：ローカルで三つのプロセスを起動し、UC-1〜3 に答える。`ORCHESTRATION_MODE` で方式を切り替えられる
  - 結果：三つのプロセスで UC-1 に答える。UC-3 は、`user_id` が A2A で届かず、申請の部分が空になる（`tests/test_a2a_processes.py` の `xfail`）。T-10 で直す。`google-adk` は、`a2a` extra の追加で 2.14.1 から 2.15.1 に上がった
- [x] T-08 状態の保存先の切り替えを実装する：`memory`、`sqlite`、`firestore`（LOC-03、STA-01）
  - 完了条件：保存先ごとに、セッションの保存と読み出しのテストが通る
  - 結果：`memory`（再起動で消える）と `sqlite`（残る）は通った。`firestore` のテストは、エミュレータがないため skip される（`FIRESTORE_EMULATOR_HOST` を設定すると動く。U-13）。`managed` は T-20。`session_store` の障害注入は、保存先を包むラッパーで行う
- [x] T-09 A2A タスクストアの切り替えを実装する：`memory`、`sqlite`、`sql`（PostgreSQL 互換）（LOC-04）
  - 完了条件：`memory` と `sqlite` で、タスクの保存と読み出し、再起動後の残り方のテストが通る（QA-01）。`sql` は T-24 で確かめる
  - 結果：`memory`（再起動で消える）と `sqlite`（残る）の保存・読み出し・削除が通った。`task_store` の障害注入はラッパーで行う。Firestore 版は作らない（ADR-0009）
- [x] T-10 `user_id` を A2A 呼び出しに載せ、専門エージェントのセッションに反映する（STA-02）
  - 完了条件：専門エージェント側の `user_id` を記録するテストが通る（U-9 の結果を書く）
  - 結果：既定では伝わらない（`A2A_USER_<context_id>` として実行される）。メタデータ経由で伝えるには、サーバー側で明示的に信頼する設定が要る。詳細は design.md 7 章
- [x] T-11 `experiments` の CLI を実装する：`run`、`report`（FLT-02、COST-04）
  - 完了条件：予測と実測を並べた表が出力される。呼び出し回数の上限が効く
  - 結果：`uv run python -m experiments.cli [--article DIR] run <シナリオ>` と `report`（`shared/expense` で実行）。上限は `EXPERIMENT_MAX_CALLS`（既定 30）。ローカルのシナリオは `specialist_down`、`model_429`、`session_store_unavailable`、`a2a_timeout`。`auth_denied` はクラウド（T-22）。UC-1〜3 を対象とし、UC-4、5 は T-13、T-15 で足す。実行には、`predictions/<シナリオ>.yaml` が先に要る
- [ ] T-38 記事ごとの Terraform フォルダ（`articles/*/infra/`）を作る（記事 1、2、4）（CLD-06）
  - 完了条件：各フォルダで `terraform validate` が通る。他の記事のリソースを含まない。001 の `infra/terraform` との関係を、design.md に書く。各記事の確認の直前に、そのフォルダだけを作る
- [ ] T-35 コミット履歴全体に、識別子と認証情報が含まれていないことを確認する（PUB-05）
  - 完了条件：履歴全体のスキャンの結果を記録する
- [ ] T-36 README の「動作確認」の表を、確認済みの項目で更新し、「記事ごとのコードの状況」の表を作成済みと作成中に分けて更新する（PUB-03）。記事を公開するたびに行う
  - 完了条件：表の内容が、タスクの結果と一致している
- [x] T-37 LICENSE を追加する（PUB-04）
  - 完了条件：MIT の LICENSE がある
