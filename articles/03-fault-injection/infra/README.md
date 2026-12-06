# 03-fault-injection のクラウドのリソース

`auth_denied`（呼び出し権限の剥奪）の測定のための Terraform。このフォルダの中だけで作成・削除する。`infra/terraform` や他の記事のリソース、state は使わない。

| 資源 | 名前 | 用途 |
| --- | --- | --- |
| サービスアカウント | `a03-fault-runtime` | デプロイした専門エージェントが動く ID |
| サービスアカウント | `a03-fault-caller` | 呼び出し側の ID。この ID のロールを外す |
| カスタムロール | `a03faultInvokerV1` | Agent Runtime を呼ぶ権限だけ。削除後 7 日は同じ ID を使えない（`custom_role_suffix` を変える） |

## 使い方（クラウドの操作は承認後）

```
cp terraform.tfvars.example terraform.tfvars   # project_id などを書く。tfvars は Git に入れない
terraform init && terraform plan               # plan までは費用が発生しない
terraform apply                                # 作成
terraform apply -var grant_caller_role=false   # auth_denied を注入（ロールを外す）
terraform apply -var grant_caller_role=true    # 復旧
terraform destroy                              # 削除
```

削除後は、`gcloud iam service-accounts list`、`gcloud iam roles list --project <ID> --show-deleted`、`gcloud ai reasoning-engines list` 相当の一覧で、残りがないことを確認する。

## クラウド版 `auth_denied` の手順（go のあとに実行する）

専門エージェントの A2A 公開は、カスタムコンテナの Agent Runtime では実装がない（`shared/expense` に Dockerfile とコンテナ契約のサーバーがなく、契約は `/api/reasoning_engine` 系で A2A ではない。U-7）。そこで、既存の `agents/sample_agent` をデプロイし、Agent Runtime の IAM の拒否が呼び出し側からどう見えるかを測る。専門エージェントを使う orchestrator 経由の経路は測らない。

1. `terraform apply`（出力から `runtime_service_account_email`、`caller_service_account_email` を得る）
2. `agents/sample_agent` で、次を環境変数に与えてデプロイする（`.env` の共有の既定値を使わない）：`AGENT_DISPLAY_NAME=sample-agent-a03`、`RUNTIME_SERVICE_ACCOUNT=<runtime の SA>`、`SESSION_BACKEND=memory`、`ENV_NAME=a03`。`make deploy` の出力の `RESOURCE_NAME` を控える
3. 付与されている状態で、`uv run python -m deploy.auth_denied_probe` を実行する（成功）
4. `terraform apply -var grant_caller_role=false` を実行し、すぐ `probe` を繰り返して、失敗に変わるまでの時間と失敗の形を記録する
5. `terraform apply -var grant_caller_role=true` を実行し、成功に戻るまでの時間を記録する
6. 後片付け：`make delete`（Agent Runtime）、`terraform destroy`、一覧で残りがないことを確認、`make tmp-check`

ロールを外して戻す測定は `deploy.auth_denied_measure`（`--infra`、`--out`、`--` のあとに Terraform の引数）で行う。作り直すときは、削除後 7 日以内なら `-var custom_role_suffix=<別の値>` を付ける。
