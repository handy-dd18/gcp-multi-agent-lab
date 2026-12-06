# 03-fault-injection のクラウドのリソース

`auth_denied`（呼び出し権限の剥奪）の測定のための Terraform。このフォルダの中だけで作成・削除する。`infra/terraform` や他の記事のリソース、state は使わない。

| 資源 | 名前 | 用途 |
| --- | --- | --- |
| サービスアカウント | `a03-fault-runtime` | デプロイした専門エージェントが動く ID |
| サービスアカウント | `a03-fault-caller` | 呼び出し側の ID。この ID のロールを外す |
| カスタムロール | `a03FaultInvokerV1` | Agent Runtime を呼ぶ権限だけ。削除後 7 日は同じ ID を使えない（`custom_role_suffix` を変える） |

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
