# 05-rag のクラウドのリソース

Terraform で作るもの：Cloud Storage のバケット（規程文書の置き場）、Vertex AI Search のデータストア。
RAG Engine のコーパスと、その Spanner（Basic）は、Terraform ではなくスクリプトで作る（Spanner は作成したままだと課金が続く）。

- 作成の前：`TF_VAR_project_id` を環境変数で渡す（リポジトリに書かない）。`terraform plan` で 2 件の追加を確かめる
- 作成：`terraform apply`、削除：`terraform destroy`（このフォルダの中で実行する）
- RAG Engine：測定の直後に、コーパスを削除し、`RagEngineConfig` の Spanner tier を `Unprovisioned` に更新する。削除後は一覧で確かめる
- 状態：plan まで確認済み（2026-12-06）。apply は、承認と開始の合図の後
