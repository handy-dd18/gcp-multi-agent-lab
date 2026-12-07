# 記事 4：権限の分離とトレース：タスク

結果は `results/` に保存する（REQ-PUB-02）。実行の前に、予測を `predictions/` に書いてコミットする。
クラウド確認の前に、`make tmp-check` で一時リソースが残っていないことを確かめる。記事は、`zenn-content` で、ブランチ `article/gcp-multi-agent-04-permissions-tracing` を作成してから書く。

- [ ] T-22 サービスアカウントを、エージェント単位に分ける（CLD-02）
  - 完了条件：`terraform plan` で、エージェントごとの SA とロールが出る。ロールを外したときの失敗の仕方を記録する（`auth_denied`）
  - 2026-12-06：`terraform apply` 済み（27 リソース。SA 3、カスタムロール 3、付与 21）。`sample_agent` を `lab-a04-policy` の SA でデプロイ（`sample-agent-a04`、最小 0、最大 1）。orchestrator の SA を借用した呼び出し（`experiments/invoke_as.py`）は HTTP 200。ロール剥奪の測定は、記事 3 の IAM 操作の完了の連絡を待つ
  - ロール剥奪（2026-12-06 21:44〜21:55 JST）：orchestrator の SA から `agent_invoker`（`aiplatform.reasoningEngines.query`）を外すと、同じ呼び出しが HTTP 403（`PERMISSION_DENIED`、reason `IAM_PERMISSION_DENIED`）で失敗した。本文は「Permission 'aiplatform.reasoningEngines.query' denied on resource …（or it may not exist）」。外した `apply` の完了から最初の 403 まで、1 回目は約 59 秒、2 回目は約 51 秒。戻した `apply` の完了から最初の 200 まで、2 回目は約 106 秒（1 回目は、確認の開始が遅れて測れていない）。ロールを戻すと元に戻った。ユーザーに返る応答の分類（D-3、D-4）は、orchestrator をクラウドで動かしていないので未測定
  - 削除（2026-12-06 22:07〜22:08 JST）：`sample-agent-a04` を削除、`terraform destroy`（27 リソース）。一覧で、`lab-a04` の SA、カスタムロール、プロジェクトの IAM の付与、Agent Runtime が無いことを確認（SA の一覧は削除の直後に 1 件残って見えたが、20 秒後に 0 件）。他の記事の資源は操作していない。費用の実績は、請求データを読める手段がなく未取得（見込みは 100 円未満）
  - 3 台（2026-12-06 22:18〜23:32 JST、`lab-a04-orchestrator`、`-policy-agent`、`-status-agent`、スタブモデル、記事 2 の `deploy.cli` を `AGENT_DISPLAY_NAME=lab-a04`、エージェントごとの SA、`STAGING_BUCKET` で使用）：ロールを外す前、UC-1〜3 は HTTP 200、`COMPLETED`、期待する内容あり（`a04_uc_baseline.jsonl`）。orchestrator の SA から `agent_invoker` を外すと、UC-1〜3 を 2 回ずつ（計 6 回）送って、すべて HTTP 200、`COMPLETED`、期待する内容なし、本文に「A2A request failed: HTTP Error 403」（`a04_uc_removed.jsonl`、`removed_text.txt`）。戻した後、期待する内容が返るまで約 80 秒（`recover_poll.txt`）。外してから最初に失敗するまでの時間は、最初の呼び出しが 153 秒後だったので測れていない
  - 3 台のクラウドのトレース（全ページを読む一覧、`traces_by_period.txt`、`traces_attributed.txt`）：3 台とも、最初のデプロイから Cloud Trace にトレースを出した。スパンのラベル `cloud.resource_id` で帰属させると、複数のエージェントのスパンが入ったトレースは 0 本。orchestrator のトレースには、専門エージェントを呼ぶクライアント側の `invoke_agent` があり、専門エージェント側の 76 スパンは別のトレース。ランタイムのログには、起動時に `resourcemanager.projects.get` の `PermissionDenied`（`telemetry_utils.py` の `_get_project`）が出ていたが、トレースの出力は止まらなかった。この権限の要否は、公式ドキュメントで未確認
  - 計装パッケージ（2026-12-06 23:18〜23:32 JST、`opentelemetry-instrumentation-httpx` を requirements に足して 3 台を作り直した。`deploy_a2_telemetry.patch`）：UC-1 と UC-2 は、orchestrator と専門エージェント 1 台にまたがる 1 本のトレース（各 162 スパン）、UC-3 は 3 台にまたがる 1 本（249 スパン）（`traces_prop_attributed.txt`）。作り直したのは、パッケージを requirements に足すと、起動済みのエージェントには反映されないため
  - 削除（2026-12-06 23:32 JST）：エージェント 3 台、`terraform destroy`（36 リソース）。一覧で、エージェント、SA、カスタムロール、バケット、プロジェクトの IAM の付与に `lab-a04` が残っていないことを確認。費用の実績は未取得（見込みは 100 円未満）
  - 追加の実測（2026-12-07 JST）。想定は `predictions/followups.yaml`。結果は `results/`
    - state_user の最小権限（`experiments/a04_state_perms.py`、コードなしの Agent Runtime、orchestrator の SA を借用）：最初の 7 権限は `sessionEvents.append` と `sessionEvents.list` が 403。8 権限（sessions の create/get/list/update、sessionEvents の append/list、memories の generate/retrieve）で 8 操作すべて成功。`sessions.run` だけの状態では 8 操作すべてが対応する権限名で 403。Terraform の既定値を 8 権限にした
    - テレメトリの指定（`sample_agent`）：指定なしでもデプロイ後の値は `true` でトレースが出た（想定と違う）。`false` では出なかった
    - `cloudtrace.agent` を外す（15 秒間隔で 8 回ずつ、全ページの一覧）：あり 8 本、外した後 0 本。応答はすべて 200。ログに送信の 403。数秒間隔で呼ぶと本数が呼び出しより少なくなる（理由は未確認）
    - 本物の LLM（gemini-3.5-flash-lite、3 台）：`agent_invoker` を外した 9 回はすべて 200、COMPLETED、取得できなかったと伝える返事。内容の捏造なし
    - 削除確認：Agent Runtime、SA、カスタムロール、バケット、IAM の付与、Terraform の state がすべて 0
  - 未実施：Cloud Trace の画面の残り（人の操作）。ADK を動かした場合の state_user の過不足
- [ ] T-23 Cloud Trace で、一つの問い合わせを一本のトレースで追えるかを確かめる（CLD-03）
  - 完了条件：トレースの画面の確認結果を、識別子を消して記録する
  - ローカル（2026-12-06、スタブモデル、A2A の 3 プロセス、UC-3）：`uv run python -m experiments.trace_local --out DIR [--propagation]`（`shared/expense`）。伝播の計装なしでは、プロセスごとに別のトレース（orchestrator、policy_agent、status_agent の各 1 本）。`TRACE_PROPAGATION=true`（httpx と Starlette の計装）では、3 サービスにまたがる 1 本のトレース（305 スパン、根 1、親の欠けたスパン 0）。orchestrator の `execute_tool policy_agent` から専門エージェントの `invoke_agent` まで、親子でつながった。Cloud Trace の画面は未確認（2026-12-07 にクラウドのトレース 5 本を利用者が画面で確認。2026-12-08 に計装なしの `invoke_agent` の下も画面で確認し、API の階層と一致。3 台が 1 本になる階層全体は画面では未確認）
  - クラウド（2026-12-06 21:31 JST ごろ、`sample_agent` 1 つ、`RUNTIME_ENABLE_TELEMETRY=true`）：Cloud Trace API の一覧で、問い合わせ 1 回につき 8 スパンのトレースが出た（`POST /api/stream_reasoning_engine` を根にするもの）。**この一覧は 1 ページ目だけ（`nextPageToken` あり）なので、本数と、変数なしで 0 本だったという記録は根拠にならない（取り下げ）**。コンソールの画面は未確認
  - TR-5（2026-12-06 21:55〜22:03 JST）：ランタイムの SA（`lab-a04-policy`）から `cloudtrace.agent` を外して 3 回呼ぶと、3 回とも HTTP 200 で応答した。トレースの本数は、1 ページ目だけの一覧（`nextPageToken` あり）なので 0 本という記録は根拠にならない（取り下げ）。トレースが失われるかは未確認
- [x] T-26 Agent Gateway が使えるかを確認する（U-10）
  - 2026-12-08 00:10 JST：ユーザーの承認で `networkservices.googleapis.com` を有効化した。依存として `edgecache.googleapis.com` も有効になった（有効な API の一覧の前後差分）。`agent-gateways list` は `us-central1` と `global` で成功し、0 件。ドキュメントが必須とする API のうち `compute`、`networksecurity`、`iap`、`agentregistry` は未有効（有効化していない）。料金ページでは Agent-to-Anywhere のリクエスト 15,000 件が 1 vCPU 時間（0.085 ドル）相当。ゲートウェイは作成していない。作成、通信は未確認
  - 2026-12-08：利用者がコンソールの「ゲートウェイ」を確認。一覧は空、「ゲートウェイを追加」のリンクと、API の有効化を求める表示あり（対象の API は未確認）。有効化と追加はしていない
  - 完了条件：結果を design.md に書く。使えれば、記事 4 の付録の材料にする
  - 2026-12-06：`gcloud network-services agent-gateways list` は、Network Services API が未有効のため PERMISSION_DENIED。API の有効化は共有インフラの範囲なので行っていない。コンソールでの確認は未実施
- [ ] T-33 記事 4：権限の分離とトレース（T-22、T-23、T-26）
  - 完了条件：同上。連載全体の「業務での考慮点」のチェックリストを含む
  - 下書き（2026-12-03）：`zenn-content` の `articles/gcp-multi-agent-04-permissions-tracing.md`（main、`published: false`）。何も測っていないので、計画の表だけの骨組み
