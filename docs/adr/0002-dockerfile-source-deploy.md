# ADR-0002 Dockerfile によるソースデプロイを既定にする

- 状態：採用
- 日付：2026-11-17

## 文脈

Agent Runtime に ADK エージェントをデプロイする方法は、次の四つがある。

1. `adk deploy agent_engine` などで、エージェントのオブジェクトをマネージドなテンプレートに載せる
2. ソースと `requirements.txt` をアップロードし、エントリポイントのモジュールとオブジェクトを指定する（`python_spec`）
3. Dockerfile を含むソースをアップロードし、Agent Runtime 側でイメージをビルドさせる（`source_packages` + `image_spec`）
4. ビルド済みのイメージを Artifact Registry から指定する（`container_spec`）

要望は「ローカルの Dockerfile でデプロイする」ことと、費用を抑えることである。

## 決定

3（ソースデプロイ）を既定とし、4（イメージデプロイ）を `--mode image` で選べるようにする。

## 理由

1 と 2 は Dockerfile を使わないので、要望に合わない。

3 と 4 はどちらもリポジトリの Dockerfile を使う。3 は SDK がソース一式を tar.gz にしてリクエストに埋め込むので、Artifact Registry、Cloud Storage のステージングバケット、ローカルの `docker push` がいずれも要らない。保管するイメージがないので、ストレージ費用も発生しない。4 は Artifact Registry の保管費用がかかり、`docker build` / `docker push` の手順も増えるが、ローカルで動かしたイメージと同一のものをデプロイできる。

検証用途では、保管費用と手順が少ない 3 を既定にした。ローカルのイメージと完全に同じものをデプロイしたい場合（ビルド環境の差を疑う場合など）に備え、4 も残した。

## 結果

- ソースのアーカイブは 8MB 以下に収める必要がある。デプロイ CLI が送信前にサイズを確認する。
- Agent Runtime 側のビルドにプロジェクトの Cloud Build API が必要かは未検証である（design.md の U-1）。
- `adk deploy` を使わないので、ADK のバージョンアップは `uv.lock` の更新として自分で行う。
