# 記事 2：分割単位（サブエージェントか A2A か）と、分割時の状態の共有：タスク

結果は `results/` に保存する（REQ-PUB-02）。実行の前に、予測を `predictions/` に書いてコミットする。
クラウド確認の前に、`make tmp-check` で一時リソースが残っていないことを確かめる。記事は、`zenn-content` で、ブランチ `article/gcp-multi-agent-02-split-unit` を作成してから書く。

- [x] T-14 サブエージェント方式とリモート方式を、同じシナリオで比べる（ARC-02、03）
  - 完了条件：応答、所要時間、障害の波及の表がある
  - 結果：予測（`predictions/split_compare.yaml`、コミット `164f4d7`）12 件のうち、9 件が一致、3 件が外れた。実行：`shared/expense` で `uv run python -m experiments.split_compare run`、表は `report`。障害は、status_agent のモデルだけに注入した（`Fault.target`）
  - 外れ1（L-1、惜しい）：応答時間（UC-1 の中央値）は、sub_agents 0.011 秒、remote 0.035 秒。remote は 0.05 秒以上と予測したが、それより速かった。差は約 3 倍で、どちらも人が感じる遅さではない
  - 外れ2・3（S-1、S-2、sub_agents）：status_agent のモデルが 6 秒遅れるとき、sub_agents は約 6 秒で成功すると予測したが、10 秒の上限を超えて `hang` になった。原因は、遅延が「ツールを呼ぶ」と「結果を文にする」の 2 回のモデル呼び出しに掛かるため。後付けの対照（待ち時間 40 秒）では、12.2 秒で正しく答えた。remote は、A2A のタイムアウトで 3 秒で切れ、UC-2 は `error`、UC-3 は規程の部分だけ答える `degraded` になった
  - 分かったこと：同一プロセスの呼び出しには、タイムアウトがない。遅さがそのままユーザーに届く。`specialist_error` では、sub_agents は UC-3 全体が `error`、remote は `degraded`（規程の部分は答える）になった。波及の仕方が違う
  - 範囲：スタブモデルの結果。実モデルでの一致は T-17（U-12）で確かめる
- [x] T-16 DB 版（SQLite）のタスクストアで、ストリーミングの再購読を確かめる（U-8）
  - 完了条件：二つのサーバープロセスで、一方で開始した購読をもう一方から再開できるか。U-8 の結果を design.md に書き、項目を閉じる
  - 予測：`predictions/resubscribe.yaml`（5 件）。SQLite で完結するローカルの確認で、クラウドは使わない。PostgreSQL 版は T-24
  - 結果：5 件すべて一致。実行：`shared/expense` で `uv run python -m experiments.resubscribe run`、表は `report`。タスクの状態は B からも読めるが、B の再購読は、最初の状態を返したあと、A の完了が届かず、エラーにもならず開いたままだった（約 60 秒観察）。理由は、イベントの流れがプロセスのメモリにあるため。結果は design.md の 7 章（U-8）
- [x] T-19 同じイメージを三回、Agent Runtime にデプロイする（CLD-01）。U-7 の結果を書く
  - 完了条件：三つがデプロイされ、UC-1〜3 に答える。実験が終わったら削除する
  - 結果（2026-12-06、途中）：三つがデプロイされ、UC-1〜3 に答えた（スタブモデル、`experiments.runtime_measure uc`）。U-7 は design.md の 9 章。**予測は、T-19 では測定の前に書いていない**（T-21 は `predictions/cold_chain.yaml`）。1 秒間隔の 10 回ずつは、A2A のクォータ（10 回/分）に当たり、UC-1 は 10/10、UC-2 は 6/10、UC-3 は 0/10 が期待する内容を含んだ（UC-3 は 8 回が HTTP 429）。13 秒間隔では、UC-1 が 9/10（1 回の理由は未確認）、UC-2 と UC-3 が 10/10、中央値はどれも 1.27 秒。削除と費用実績は、下の T-21 のあとに行った（2026-12-06 23:27〜、`deploy.cli delete -y` と `terraform destroy`、Runtime・SA・IAM の追加・バケットが一覧に残っていないことを確認）。費用：請求額は未確認。リクエスト処理時間の合計 484 秒を 3 インスタンス分（1 vCPU、2 GiB）で見積もると約 0.04 USD、約 3.5 時間ずっと課金されたと仮定した上限は約 1.1 USD
- [x] T-21 コールドスタートの連鎖を計測する（CLD-04）
  - 完了条件：三つが順に起動するときの応答時間の表がある
  - 結果（2026-12-06、`experiments.runtime_measure chain --pattern XYXYX --wait 1000`、`predictions/cold_chain.yaml` の 4 件のうち 3 件が一致、1 件が外れ）：連鎖のコールド（UC-3）63.87、63.45、63.68 秒、直後のウォーム 1.69、1.59、1.96 秒。`policy_agent` のコールド 31.91、42.35 秒、`status_agent` 43.43、43.10 秒、orchestrator（呼び出し先は起動済み）23.04、21.84 秒。外れた C-3：連鎖は、個別の合計（約 103 秒）の約 62% で、足し算にならなかった。orchestrator のコールドに、長い方の専門エージェントを足した約 66 秒に近いが、呼び出しの順序は記録しておらず、並行起動は未確認
- [ ] T-24 一時リソース（PostgreSQL 互換）で、A2A タスクストアの「メモリ」と「DB」を比べる（COST-02、03）
  - 完了条件：比べた結果の表がある。作成から削除までを同じ日に行い、`make tmp-check` が通る
  - **保留（2026-12-06 の方針：お金のかかる検証は、ユーザーの指示があるまで実施しない）。計画だけを残す**
  - 計画：(1) 作成の前に、公式の料金ページで `tier` と単価を確認し、見込みを書いて承認を得る。(2) 実際の `gcloud` の一覧（特に `alloydb clusters list` のリージョン指定）で `make tmp-check` を確かめる。(3) `make tmp-create` で作成し、`task_store_builder` に DB 版を渡した `A2aAgent` を 1 つデプロイして、メモリ版と、タスクの保持（インスタンスの停止をまたぐ）と応答時間を比べる。(4) 同じ日に、`make tmp-destroy`、`deploy.cli delete -y`、`make tmp-check` で削除と確認を行う
  - 見込み費用：未確認（料金ページの確認が先）。DB は常時課金なので、作成から削除までを数時間以内にする
- [x] T-25 `make tmp-create`、`tmp-check`、`tmp-destroy` を実装する（COST-02、03）
  - 完了条件：T-24 の前に完了している。残っているときに作成が止まるテストが通る
  - 結果（2026-12-06）：`shared/expense/experiments/tmp_resources.py`、`make tmp-check|tmp-create|tmp-destroy`、`infra/temporary/`（Cloud SQL の PostgreSQL。`terraform validate` は通過）。テスト 5 件が通る（残っているとき作成が `apply` の前に止まる、一覧の失敗を「残っていない」と読まない、を含む）。**未確認**：実際の `gcloud` の一覧（特に `alloydb clusters list` のリージョン指定）と `terraform apply`。マシンの種類（`tier`）と料金は、T-24 の作成の前に公式の料金ページで確認して決める
- [x] T-27 無料トライアルの開始日と解約期限を確認する
  - 日付と金額は、手元で管理する
- [ ] ~~T-28~~ 個人の Google アカウントで、GE App を作成できるかを確認する（U-11、GEA-01）
  - **対象外（2026-12-07、ユーザーの判断）：GE App は個人では用意が難しいため、記事 2 の検証対象外とする。実施しない**
- [ ] ~~T-29~~ 作成できた場合、エージェントを登録して、呼び出せるかを確認する（GEA-01）
  - **対象外（2026-12-07、ユーザーの判断）：GE App は個人では用意が難しいため、記事 2 の検証対象外とする。実施しない**
- [ ] T-31 記事 2：分割単位と、分割時の状態の共有（T-14、T-21、T-24）
  - 完了条件：同上。GE App への登録は対象外であることを書く
  - 下書き（2026-12-03）：`zenn-content` の `articles/gcp-multi-agent-02-split-unit.md`（main、`published: false`）。T-14 と U-9 のローカルの結果だけを書き、デプロイ、コールドスタート、DB 版、GE App は未確認にしてある
- [x] T-14R サブエージェント方式とリモート方式の比較を、実モデルでも行う（U-12 の記事 2 の分）
  - 完了条件：同じシナリオの分類を、スタブの結果と並べた表がある
  - 予測：`predictions/real_split_compare.yaml`。実行：`shared/expense` で `uv run python -m experiments.split_compare run --model gemini`
  - 費用の見込み（実行の前に記載）：`gemini-3.5-flash-lite`、標準、global。公式の料金ページで入力 0.30 USD、出力（思考を含む）2.50 USD／100 万トークン。質問は 33 回、モデルのリクエストは約 150 回の見込みで、約 0.2 USD（約 30 円、1 USD=150 円と仮定）。リクエストは 300 回で打ち切る（`MODEL_MAX_REQUESTS=300`。1 回が入力 3,000、出力 500 トークンでも約 0.65 USD、約 100 円）。クラウドの資源は作らず、プロセスが終われば課金は止まる
  - 結果（2026-12-07）：予測 12 件のうち 10 件が一致、2 件が外れた（S-1、S-2 のリモート方式。20 秒のタイムアウトで切れず、45 秒の上限まで応答なし）。モデルのリクエストは追加の確認を含めて 137 回、入力 247,229、出力 5,645 トークン、約 0.09 USD。クラウドの資源は作っていない
  - 原因の確認：`sse-starlette` 3.7.1 の接続維持の送信（15 秒ごと）。スタブで遅れ 25 秒のとき、A2A のタイムアウト 10、14 秒は切れ、16、20 秒は約 50 秒後に成功した（`results/stub_a2a_timeout_vs_ping.txt`、`results/real_slow_remote_events.txt`）
- [x] T-14T A2A のタイムアウトが 15 秒を超えると切れないことを、Agent Runtime の上で確かめる
  - 完了条件：10 秒と 20 秒の結果の表がある。資源を削除して、一覧で確認する
  - 予測：`predictions/runtime_timeout.yaml`。実行：`shared/expense` で `uv run python -m experiments.runtime_timeout run`
  - 費用の見込み（実行の前に記載）：`status_agent` の 1 台（1 vCPU、2 GiB、0〜1 インスタンス）。単価は 1 vCPU 毎時 0.085 USD、1 GiB 毎時 0.009 USD。リクエストの処理は約 5 分で約 0.01 USD。作成から削除まで 1 時間ずっと課金されたと仮定しても約 0.1 USD（約 15 円）。1 日放置しても、最小 0 台なので待機の課金はなく、24 時間課金されたと仮定した上限でも約 2.5 USD（約 370 円）。モデルはスタブ
  - 結果（2026-12-07 08:54〜09:03）：予測 3 件すべて一致。接続維持の行は 18.1、33.7、49.5 秒に届き、10 秒は 12.0 秒で切れ、20 秒は 54.4 秒で成功した。`status_agent` 1 台を作成して削除し、Runtime、SA、IAM の追加、バケット、Terraform の state が残っていないことを確認した。費用は、ずっと課金されたと仮定して約 0.02 USD（請求額は未確認）
- [ ] T-21O 連鎖のコールドでの専門エージェントの呼び出し順序を記録する（T-21 の説明の確認）
  - 完了条件：二つの呼び出しの開始と終了の時刻の表がある。予測：`predictions/call_order.yaml`
  - 費用の見込み（実行の前に記載、公式の料金ページ）：Agent Runtime は 1 vCPU 時 0.085 USD、1 GiB 時 0.009 USD、次のリクエストを待つアイドルは非課金。三つ（1 vCPU、2 GiB）が 2 時間ずっと課金されたと仮定した上限は約 0.62 USD（約 93 円、1 USD=150 円と仮定）。最小インスタンス 0 のため、放置 1 日でもアイドルは非課金の扱い。終了後に削除する
  - **一時停止（2026-12-08 00:18 JST）**：コンソールに「無料トライアルのクレジットは Gemini platform の利用に適用されない」という警告が出たため。三つのデプロイのあと、最初の 1000 秒の待機中に止めた。エージェントは一度も呼んでおらず、結果はない。Runtime、SA、IAM の追加、バケット、Terraform の state が残っていないことを確認した。再開は費用の前提を確認してから：`terraform apply`、`RUNTIME_TRACE_CALLS=true` で `deploy.cli create`、`python -m experiments.call_order run`
- T-24 の状況（2026-12-08）：未実施。公式の単価から、Cloud SQL（db-f1-micro、SSD 10 GiB、パブリック IPv4）を 1 日置いた場合は約 0.55 USD。Cloud SQL を使わない代替があるため、実施せず選択を待つ

