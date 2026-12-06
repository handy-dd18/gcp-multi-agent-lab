# 記事 4：権限の分離とトレース：タスク

結果は `results/` に保存する（REQ-PUB-02）。実行の前に、予測を `predictions/` に書いてコミットする。
クラウド確認の前に、`make tmp-check` で一時リソースが残っていないことを確かめる。記事は、`zenn-content` で、ブランチ `article/gcp-multi-agent-04-permissions-tracing` を作成してから書く。

- [ ] T-22 サービスアカウントを、エージェント単位に分ける（CLD-02）
  - 完了条件：`terraform plan` で、エージェントごとの SA とロールが出る。ロールを外したときの失敗の仕方を記録する（`auth_denied`）
  - 2026-12-06：`terraform apply` 済み（27 リソース。SA 3、カスタムロール 3、付与 21）。`sample_agent` を `lab-a04-policy` の SA でデプロイ（`sample-agent-a04`、最小 0、最大 1）。orchestrator の SA を借用した呼び出し（`experiments/invoke_as.py`）は HTTP 200。ロール剥奪の測定は、記事 3 の IAM 操作の完了の連絡を待つ
  - ロール剥奪（2026-12-06 21:44〜21:55 JST）：orchestrator の SA から `agent_invoker`（`aiplatform.reasoningEngines.query`）を外すと、同じ呼び出しが HTTP 403（`PERMISSION_DENIED`、reason `IAM_PERMISSION_DENIED`）で失敗した。本文は「Permission 'aiplatform.reasoningEngines.query' denied on resource …（or it may not exist）」。外した `apply` の完了から最初の 403 まで、1 回目は約 59 秒、2 回目は約 51 秒。戻した `apply` の完了から最初の 200 まで、2 回目は約 106 秒（1 回目は、確認の開始が遅れて測れていない）。ロールを戻すと元に戻った。ユーザーに返る応答の分類（D-3、D-4）は、orchestrator をクラウドで動かしていないので未測定
  - 削除（2026-12-06 22:07〜22:08 JST）：`sample-agent-a04` を削除、`terraform destroy`（27 リソース）。一覧で、`lab-a04` の SA、カスタムロール、プロジェクトの IAM の付与、Agent Runtime が無いことを確認（SA の一覧は削除の直後に 1 件残って見えたが、20 秒後に 0 件）。他の記事の資源は操作していない。費用の実績は、請求データを読める手段がなく未取得（見込みは 100 円未満）
- [ ] T-23 Cloud Trace で、一つの問い合わせを一本のトレースで追えるかを確かめる（CLD-03）
  - 完了条件：トレースの画面の確認結果を、識別子を消して記録する
  - ローカル（2026-12-06、スタブモデル、A2A の 3 プロセス、UC-3）：`uv run python -m experiments.trace_local --out DIR [--propagation]`（`shared/expense`）。伝播の計装なしでは、プロセスごとに別のトレース（orchestrator、policy_agent、status_agent の各 1 本）。`TRACE_PROPAGATION=true`（httpx と Starlette の計装）では、3 サービスにまたがる 1 本のトレース（305 スパン、根 1、親の欠けたスパン 0）。orchestrator の `execute_tool policy_agent` から専門エージェントの `invoke_agent` まで、親子でつながった。Cloud Trace の画面は未確認
  - クラウド（2026-12-06 21:31 JST ごろ、`sample_agent` 1 つ。`RUNTIME_ENABLE_TELEMETRY=true` で再デプロイ）：Cloud Trace API の一覧で、問い合わせ 1 回につき 1 本のトレース（8 スパン：`POST /api/stream_reasoning_engine`、`invoke_workflow`、`invoke_agent`、`generate_content`、`execute_tool` など）。テレメトリの変数を付ける前は 0 本。コンソールの画面は未確認。複数エージェントを通る 1 本は、記事 2 のデプロイ手順待ち
  - TR-5（2026-12-06 21:55〜22:03 JST）：ランタイムの SA（`lab-a04-policy`）から `cloudtrace.agent` を外して 3 回呼ぶと、3 回とも HTTP 200 で応答し、その間のトレースは 0 本。ロールを戻して 3 回呼ぶと、6 本（問い合わせ 3 回分と、セッション作成 3 回分と推測）。応答は成功し、トレースだけが失われる
- [ ] T-26 Agent Gateway が使えるかを確認する（U-10）
  - 完了条件：結果を design.md に書く。使えれば、記事 4 の付録の材料にする
  - 2026-12-06：`gcloud network-services agent-gateways list` は、Network Services API が未有効のため PERMISSION_DENIED。API の有効化は共有インフラの範囲なので行っていない。コンソールでの確認は未実施
- [ ] T-33 記事 4：権限の分離とトレース（T-22、T-23、T-26）
  - 完了条件：同上。連載全体の「業務での考慮点」のチェックリストを含む
  - 下書き（2026-12-03）：`zenn-content` の `articles/gcp-multi-agent-04-permissions-tracing.md`（main、`published: false`）。何も測っていないので、計画の表だけの骨組み
