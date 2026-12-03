# 01-base-and-state のクラウドのリソース

Memory Bank の検索を、埋め込みモデルで比べるためのリソース。コードを持たない Agent Engine を 2 つ作る（既定の `text-embedding-005` と `text-multilingual-embedding-002`）。他の記事のリソースは含めない。API の有効化は、共有の `infra/terraform` が行う。

```bash
export TF_VAR_project_id=<PROJECT_ID>
terraform init
terraform apply
terraform destroy   # 検証が終わったら削除する
```

エージェント本体（Agent Runtime）のデプロイは、これまでどおり `agents/sample_agent` のデプロイ CLI で行う。
