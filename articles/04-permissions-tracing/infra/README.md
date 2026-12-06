# 04-permissions-tracing のクラウドのリソース

エージェント単位のサービスアカウントとロール（T-22）。名前の接頭辞は `lab-a04`。他の記事のリソースは含めない。API の有効化は共有の `infra/terraform` が行うので、ここでは触れない。

```bash
export TF_VAR_project_id="$(gcloud config get-value project)"   # リポジトリには書かない
terraform init
terraform plan      # 作るものの確認（無料。この段階では何も作らない）
terraform apply     # 作成（承認後）
terraform destroy   # 削除
```

ロールを外す測定は `withheld_roles` で行う。例：`-var='withheld_roles={orchestrator=["agent_invoker"]}'`。
`terraform.tfstate` はこのフォルダに置かれる（Git の管理外）。
