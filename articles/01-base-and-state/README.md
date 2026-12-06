# 記事 1：土台のデプロイと、状態の置き場所

## この記事で理解したいこと

セッションと記憶を、メモリ、SQLite、Firestore、マネージド（Sessions / Memory Bank）に置いたとき、再起動で何が残り、何が消えるのか。エージェントの状態は、どこに置くのが業務向きか。

## このフォルダの中身

| パス | 内容 |
| --- | --- |
| `tasks.md` | この記事のためのタスク（番号は `specs/002-multi-agent-a2a/tasks.md` と共通） |
| `predictions/` | 実行の前に書いて、コミットする予測 |
| `infra/` | この記事のためのクラウドのリソース（Terraform）。このフォルダの中で作成・削除する |
| `results/` | 実測の結果。Git の管理外 |

アプリケーションのコードは、全記事で共通の `shared/expense/` にある。要件と設計は `specs/002-multi-agent-a2a/` にある。

## 動作確認の手順

予測は `predictions/` の内容と見比べる。クラウドの手順は、`gcloud` の認証（ADC を含む）と、共有の `infra/terraform` の適用が済んでいることが前提。

### 1. ローカル（メモリ、SQLite、Firestore）

```bash
make setup
docker run -d --rm --name fs-emu -p 8686:8686 \
  gcr.io/google.com/cloudsdktool/google-cloud-cli:emulators \
  gcloud emulators firestore start --host-port=0.0.0.0:8686
cd shared/expense   # エミュレータの起動を数秒待つ
uv run python -m experiments.restart run && uv run python -m experiments.restart report
uv run python -m experiments.memory_ops run && uv run python -m experiments.memory_ops report
export FIRESTORE_EMULATOR_HOST=localhost:8686
uv run python -m experiments.firestore_ops run && uv run python -m experiments.firestore_ops report
docker stop fs-emu
```

### 2. マネージドの Sessions と Memory Bank（C-1〜C-5）

ランタイムのサービスアカウントには、`roles/aiplatform.user` のほかに、`aiplatform.sessions.get`、`sessions.create`、`sessionEvents.list`、`sessionEvents.append`、`memories.retrieve`、`memories.generate` の権限が必要になる。足りないと、一部の呼び出しだけが 403 で失敗し、記憶の生成は API が成功しても記憶にならない。

`agents/sample_agent/.env` は `SESSION_BACKEND=managed` にする。前回の `results/cloud_state.json` は、別の名前に変えておく。

```bash
cd agents/sample_agent
export MEMORY_BACKEND=memory_bank
S=../../articles/01-base-and-state/cloud_state.py
uv run python -m deploy.cli deploy
uv run python $S seed
uv run python $S memory
uv run python $S search          # C-5。記憶の生成に数十秒かかる
# コンソールのログに "Shutting down" が出ることを、待った後に確かめる
uv run python $S memories-before # 待つ前に実行する（P-7、P-9）
# 15〜20 分、何も送らずに待つ
uv run python $S after-restart   # C-1〜C-3。この後のログに、2 回目の "ADK app is ready" が出る
uv run python $S memories-after-restart
uv run python -m deploy.cli deploy
uv run python $S after-redeploy  # C-4
uv run python $S memories-after-redeploy  # P-8
uv run python -m deploy.cli delete
```

### 3. 埋め込みモデルの比較（E-1〜E-4）

```bash
export TF_VAR_project_id=<PROJECT_ID>
terraform -chdir=articles/01-base-and-state/infra init
terraform -chdir=articles/01-base-and-state/infra apply
(cd agents/sample_agent && uv run python ../../articles/01-base-and-state/embedding_compare.py)
terraform -chdir=articles/01-base-and-state/infra destroy
```

最後に `cd agents/sample_agent && uv run python -m deploy.cli list` で、何も残っていないことを確かめる。

### 4. 記憶が再起動の後も残るか（P-1〜P-6）

```bash
cd shared/expense
P=../../articles/01-base-and-state/persistence.py
uv run python $P memory
# Firestore のエミュレータを起動してから
FIRESTORE_EMULATOR_HOST=localhost:8686 GOOGLE_CLOUD_PROJECT=demo-lab uv run python $P firestore-emulator
# 実環境（データベースを Terraform で作り、測った後に destroy する）
export TF_VAR_project_id=<PROJECT_ID>
terraform -chdir=../../articles/01-base-and-state/infra-firestore apply
GOOGLE_CLOUD_PROJECT=$TF_VAR_project_id uv run python $P firestore-real
terraform -chdir=../../articles/01-base-and-state/infra-firestore destroy
```
