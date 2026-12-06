# 記事 5：クラウドの検証の手順

2026-12-06 に実行した手順を、実行した順に書く。結果は `../results/`（Git の管理外）に保存される。
プロジェクト ID は、環境変数で渡す（リポジトリには書かない）。

```bash
export GOOGLE_CLOUD_PROJECT=<プロジェクト ID>
export TF_VAR_project_id=$GOOGLE_CLOUD_PROJECT
```

## ローカルの実験（T-42、T-44）

LLM は呼ばない（スタブ）。結果は `../results/` に保存される。

```bash
cd shared/expense
uv run python -m experiments.rag_cli run rag_search          # 検索の外れ（R-2、R-3）
uv run python -m experiments.rag_cli run rag_retriever_down  # 検索の失敗（R-1）
uv run python -m experiments.rag_cli run rag_acl             # 部署による閲覧の制限（R-4）
uv run python -m experiments.rag_cli run rag_acl_control     # R-4 の対照
uv run python -m experiments.rag_cli run rag_c1_changed      # C-1 変更
uv run python -m experiments.rag_cli run rag_c2_removed      # C-2 削除
uv run python -m experiments.rag_cli run rag_c3_metadata_only  # C-3 属性だけの変更
uv run python -m experiments.rag_cli run rag_c4_moved        # C-4 移動
uv run python -m experiments.rag_cli run rag_c5_unchanged    # C-5 変更なしの再取り込み
uv run python -m experiments.rag_cli run rag_c6_partial_failure  # C-6 途中の失敗
uv run python -m experiments.rag_cli report                  # 予測と結果の突き合わせ
```

取り込みを単独で試すときは、`python -m expense.rag.cli plan|apply --source DIR --index FILE` を使う。

## 1. 基盤の作成

Vertex AI Search の API を有効にしてから、Terraform でバケット、データストア、サービスアカウントを作る。

```bash
gcloud services enable discoveryengine.googleapis.com --project=$GOOGLE_CLOUD_PROJECT
cd articles/05-rag/infra
terraform init
terraform plan
terraform apply
```

T-47 のときは、データストアを除いて作った（削除したデータストアの ID は、削除の完了まで再利用できない）。

```bash
terraform apply -target=google_storage_bucket.docs -target=google_service_account.ingest \
  -target=google_project_iam_member.ingest -target=google_project_iam_member.gcs_publisher
```

## 2. Vertex AI Search（T-45）

```bash
cd articles/05-rag/cloud
uv sync
uv run python -I baseline.py    # 9 件を INCREMENTAL で取り込む（../results/vais/baseline.json）
uv run python -I cscen.py       # C-5、C-1、C-2（INCREMENTAL、FULL）、C-3、C-4（../results/vais/c_run.json）
```

## 3. ADK の検索ツール（T-49、Vertex AI Search）

データストアがある間に行う。`gemini-3.5-flash-lite` は `global` で使う。

```bash
GOOGLE_CLOUD_LOCATION=global T49_MODEL=gemini-3.5-flash-lite uv run python -W ignore -I t49_search.py
```

## 4. RAG Engine（T-46）

新しいプロジェクトでは、Spanner モードのままコーパスを作ると拒否される（2026-12-06 21:36 JST、`INVALID_ARGUMENT`）。

```bash
gcloud services enable vectorsearch.googleapis.com --project=$GOOGLE_CLOUD_PROJECT
uv run python -W ignore -I -c "import sys; sys.path.insert(0,'.'); import rag_engine as R; print(R.serverless())"
uv run python -W ignore -I rcscen.py    # 基準と C-5、C-1、C-2、C-3、C-4（../results/rag_c_run.json）
uv run python -W ignore -I t49_rag.py   # ADK の RAG 検索ツール（../results/t49_rag.json）
```

## 5. Cloud Storage のイベントによる取り込み（T-47）

```bash
gcloud services enable run.googleapis.com cloudfunctions.googleapis.com eventarc.googleapis.com --project=$GOOGLE_CLOUD_PROJECT
uv run python -W ignore -I rag_baseline.py     # コーパスの作成と基準の取り込み
cd fn
gcloud functions deploy rag-ingest-a05 --gen2 --project=$GOOGLE_CLOUD_PROJECT --region=us-central1 \
  --runtime=python312 --source=. --entry-point=on_change \
  --trigger-event-filters="type=google.cloud.storage.object.v1.finalized" \
  --trigger-event-filters="bucket=$GOOGLE_CLOUD_PROJECT-rag-docs-a05" --trigger-location=us-central1 \
  --service-account=rag-ingest-a05@$GOOGLE_CLOUD_PROJECT.iam.gserviceaccount.com \
  --trigger-service-account=rag-ingest-a05@$GOOGLE_CLOUD_PROJECT.iam.gserviceaccount.com \
  --build-service-account=projects/$GOOGLE_CLOUD_PROJECT/serviceAccounts/rag-ingest-a05@$GOOGLE_CLOUD_PROJECT.iam.gserviceaccount.com \
  --set-env-vars=PROJECT_ID=$GOOGLE_CLOUD_PROJECT,DOCS_BUCKET=$GOOGLE_CLOUD_PROJECT-rag-docs-a05,CORPUS_NAME=policy-docs-a05 \
  --memory=512Mi --timeout=300s --max-instances=2 --quiet
cd ..
uv run python -W ignore -I lag.py              # アップロードから反映までの遅れ（../results/t47_lag.json）
gcloud logging read 'resource.type=cloud_run_revision AND resource.labels.service_name=rag-ingest-a05 AND (textPayload:"event type" OR textPayload:"imported=")' \
  --project=$GOOGLE_CLOUD_PROJECT --order=asc --format="value(timestamp,textPayload)"
```

デプロイの前に、Eventarc のサービスエージェントの権限が伝わるまで数分かかる。ビルド用のサービスアカウントには、`infra/event.tf` で権限を付けたものを指定する。

## 6. 削除と確認

```bash
gcloud functions delete rag-ingest-a05 --gen2 --region=us-central1 --project=$GOOGLE_CLOUD_PROJECT --quiet
uv run python -W ignore -I -c "import sys; sys.path.insert(0,'.'); import rag_engine as R; R.delete_corpus(R.corpus())"
cd ../infra && terraform destroy
```

関数のデプロイで自動作成された `gcf-v2-sources-…`、`gcf-v2-uploads-…` のバケットと、Artifact Registry の `gcf-artifacts` は、中身が自分のものだけであることを確かめてから削除した。

削除の確認は、次の一覧が 0 件になることで行う（バケットは、他の記事のものだけが残る）。

```bash
gcloud functions list --project=$GOOGLE_CLOUD_PROJECT
gcloud pubsub topics list --project=$GOOGLE_CLOUD_PROJECT
gcloud storage buckets list --project=$GOOGLE_CLOUD_PROJECT
gcloud iam service-accounts list --project=$GOOGLE_CLOUD_PROJECT
```

RAG のコーパスとデータストアは、REST の一覧（`ragCorpora`、`dataStores`）で 0 件を確かめた。`ragEngineConfig` は Serverless のまま残した（Spanner モードに戻すと、課金が始まる恐れがあるため）。
