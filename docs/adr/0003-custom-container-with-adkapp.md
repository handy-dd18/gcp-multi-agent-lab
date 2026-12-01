# ADR-0003 カスタムコンテナの中で AdkApp を包む

- 状態：採用
- 日付：2026-11-17

## 文脈

カスタムコンテナでは、Agent Runtime のコンテナ契約（`GET /`、`POST /api/reasoning_engine`、`POST /api/stream_reasoning_engine`）を自分で実装する。契約の各ルートには、`class_method` の名前と入力が届く。ADK の機能（セッション、メモリ、ストリーミング）をこの契約に対応づける方法を決める必要がある。

## 決定

`agentplatform.frameworks.adk.AdkApp` でエージェントを包み、FastAPI のサーバーが `class_method` の名前で `AdkApp` のメソッドを呼び出す。呼び出せるメソッドは `server/contract.py` の許可リストに限り、同じリストをデプロイ時の `class_methods` 宣言にも使う。

## 理由

`AdkApp` は、マネージドデプロイ（ADR-0002 の選択肢 1）で Agent Runtime が使う実装と同じものである。メソッド名・入出力の形式が SDK、コンソールのプレイグラウンド、GE App の期待と一致するので、これらのクライアントからそのまま呼べる。ADK の `Runner` を直接使って同じメソッド群を自作すると、入出力の形式を Agent Runtime 側の期待に合わせ続ける保守が生じる。

許可リストを置くのは、`getattr` による動的な呼び出しを、宣言したメソッドに限るためである。宣言とサーバーを同じ定義から作ることで、SDK が生成するクライアントメソッドとサーバーが受け付けるメソッドがずれない。

## 結果

- `AdkApp` の同期メソッドは内部でイベントループを回すので、サーバーはそれらをスレッドプールで実行する。
- `AdkApp` のメソッドが SDK の更新で変わった場合は、`register_operations()` と許可リストを比べる単体テストが失敗して気付ける。
