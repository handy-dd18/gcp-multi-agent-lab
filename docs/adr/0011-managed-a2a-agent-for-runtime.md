# ADR-0011 Agent Runtime には、マネージドの A2aAgent で A2A を公開する

- 状態：採用（U-7 の確認の途中）
- 日付：2026-12-06

## 文脈

REQ-CLD-01 は、同じイメージを `AGENT_ROLE` だけ変えて三回デプロイする方針だった。しかし、公式ドキュメント（2026-12-06 に確認、Preview）で、Agent Runtime の A2A は `A2aAgent` テンプレートに対してだけ書かれている。カスタムコンテナの契約（`GET /`、`POST /api/reasoning_engine`、`POST /api/stream_reasoning_engine`）に A2A のルートはなく、カスタムコンテナで A2A を公開する方法は書かれていない。

## 決定

三つの役割（orchestrator、policy_agent、status_agent）を、`A2aAgent`（`vertexai.agent_engines.templates.a2a`）で包み、`client.runtimes.create(agent=...)` で三回デプロイする（`expense/common/runtime_a2a.py`、`deploy/cli.py`）。カスタムコンテナで A2A を載せる案は採らない。

## 理由

- 公式ドキュメントに経路がある。カスタムコンテナは、A2A のパスを Runtime が通すかが、デプロイするまで分からず、外れたときに自作のサーバーが無駄になる。
- ローカルで次を確認した（`tests/test_runtime_a2a.py`）。`A2aAgent.set_up()` が REST（HTTP+JSON）のルートを作り、ADK の `RemoteA2aAgent` から呼べる。`task_store_builder` で、タスクストアを差し替えられる（ドキュメントには記載がなく、署名で確認した）。

## 結果

- REQ-CLD-01 の「同じイメージを三回」は成り立たない。三つは、同じコードと、役割だけが違う `A2aAgent` である。
- A2A の公開はテンプレートの仕様に従う。呼び出しは IAM のベアラートークンが要り、公開のエージェントカードはない（認証付きのカードだけ）。
- 未確認（クラウド）：デプロイ（pickle と `extra_packages`）が通るか、Runtime の URL（`/a2a/v1/...`）がコンテナ側のルート（`/a2a/message:send`）に対応するか、タスクストアを DB にしたときの動作。結果は design.md の U-7 に書く。
