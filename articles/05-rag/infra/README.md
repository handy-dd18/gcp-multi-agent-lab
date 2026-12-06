# 05-rag のクラウドのリソース

Terraform で作るもの：Cloud Storage のバケット（規程文書の置き場）、Vertex AI Search のデータストア。
RAG Engine のコーパスは、Terraform ではなくスクリプトで作る。新しいプロジェクトでは Spanner モードを作れず、Serverless モードで測った（記事 5）。

- 作成の前：`TF_VAR_project_id` を環境変数で渡す（リポジトリに書かない）。`terraform plan` で 2 件の追加を確かめる
- 作成：`terraform apply`、削除：`terraform destroy`（このフォルダの中で実行する）
- RAG Engine：測定の直後に、コーパスを削除し、`RagEngineConfig` の Spanner tier を `Unprovisioned` に更新する。削除後は一覧で確かめる
- 状態：2026-12-06 に作成・測定・削除を済ませた（`terraform state` は 0 件）。再実行するときは、Vertex AI Search のデータストアが、前回の削除の完了まで同じ ID で作れない場合がある。関数（`cloud/fn`）は `gcloud functions deploy` で作り、`event.tf` のサービスアカウントをビルドにも指定する
