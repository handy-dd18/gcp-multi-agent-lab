# クラウド実測の手順（記事 4、go を受けてから実行）

実行順序は a2 → a3 → a4 → a5 の直列。go が出るまで `apply` とデプロイはしない。

## 前提と未解決の点

- **expense の三つのエージェントを Agent Runtime に出す手順は、まだ無い**（T-19、記事 2 の担当。U-7 未確認）。このブランチのデプロイ CLI は `agents/sample_agent` 用。
- そこで、T-22 は `sample_agent` を使う形にする。専門エージェント役を `lab-a04-policy` の SA でデプロイし、orchestrator 役は `lab-a04-orchestrator` の SA を借用して（impersonation）ワークステーションから呼ぶ。orchestrator をクラウドで動かさなくても、IAM の失敗の仕方は見られる。
- T-23 のクラウドは、まず `sample_agent` 1 つで Cloud Trace にスパンが出ることを見る。複数エージェントを通る 1 本のトレースは、記事 2 のデプロイ手順ができてから。できていなければ「未確認」と書く。
- 記事 3 も `auth_denied` でクラウドの IAM を触る（T-22）。この記事の SA とロールは `lab-a04` の接頭辞で、記事 3 のものとは名前が衝突しない。ロールを外す操作は、この記事の SA にだけ行う。

## 手順

1. 事前：`make tmp-check` 相当（`gcloud` の一覧で、`lab-a04` の SA、カスタムロール、Agent Runtime が無いこと）。他の記事のフォルダに `terraform.tfstate` が混ざっていないこと。
2. `terraform apply`（このフォルダ。`deployer_members`、`impersonators` に自分を指定。値はコマンドラインで渡し、コミットしない）。
3. `sample_agent` を `RUNTIME_ENABLE_TELEMETRY=true` を付けて、`AGENT_DISPLAY_NAME=sample-agent-a04`、`RUNTIME_SERVICE_ACCOUNT=<lab-a04-policy の SA>` でデプロイする。最小 0、最大 1。
4. 正常：orchestrator の SA を借用して問い合わせ、成功を記録する（基準）。
5. 外す：`terraform apply -var='withheld_roles={orchestrator=["agent_invoker"]}'`。直後から数分、同じ呼び出しを繰り返し、HTTP ステータス、エラー本文、成功から失敗に変わるまでの時間を記録する（D-1、D-2）。
6. 戻す：`withheld_roles` を外して `apply`。復旧までの時間を記録する（D-5）。
7. トレース：Cloud Trace の画面で、スパンの有無、サービス名、スパン名を記録する。識別子は消す（TR-4）。`cloudtrace.agent` を外した SA での応答も見る（TR-5）。
8. T-26：コンソールで Agent Gateway の作成画面まで進み、使えるか、前提条件は何かを記録する。作成は、費用の確認ができてから。
9. 削除の前に、値を記事の下書きへ写す。その後、エージェントを削除し、`terraform destroy`。`gcloud` の一覧で、SA、カスタムロール、IAM の付与、Agent Runtime が無いことを確認する。カスタムロールは削除後 7 日は同じ ID で作り直せない。

## 費用

SA、カスタムロール、IAM は無料。Agent Runtime は最小 0 で待機料金は小さい。呼び出しは数十回、スタブではなく Gemini を使うので数円以下の見込み。実行前に、デプロイ後の請求の見え方を再確認する。無料クレジット残高は約 4.7 万円。

## 未検証のまま持っているもの

- Agent Runtime への REST 呼び出しの形（`:streamQuery`、`class_method=async_stream_query`）と、借用した SA の資格情報での呼び出しは、2026-12-06 に HTTP 200 で確認済み。以下は確認前の記述：`shared/expense/experiments/invoke_as.py`（`--dry-run` で要求を表示できる）はこの推測に基づく。借用した SA の資格情報での呼び出しも未確認。手順 4 で確かめる。
- IAM の反映の遅れの大きさ。
