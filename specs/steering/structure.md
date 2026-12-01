# リポジトリ構成

一つのリポジトリに、アプリ（エージェント）とインフラをディレクトリで分けて置くモノレポ構成をとる。判断の理由は [ADR-0001](../../docs/adr/0001-monorepo-layout.md) に書いた。

```text
.
├── Makefile                      # 開発・デプロイの入口（make help）
├── specs/                        # 仕様（SDD）
│   ├── steering/                 # 全機能に共通する方針
│   └── NNN-<slug>/               # 機能ごとの requirements / design / tasks
├── docs/adr/                     # 設計判断の記録
├── infra/terraform/              # 共有インフラ（API、IAM、SA、任意の AR・Secret・予算）
└── agents/
    └── sample_agent/             # エージェント 1 つ = 独立した uv プロジェクト
        ├── Dockerfile            # Agent Runtime のコンテナ契約を満たすイメージ
        ├── pyproject.toml / uv.lock
        ├── sample_agent/         # ADK エージェント本体（adk web が読む）
        │   ├── agent.py          # root_agent と build_agent()
        │   ├── config.py         # 環境変数の検証
        │   ├── prompts.py
        │   └── tools/            # ツール登録（builtin.py、mcp.py）
        ├── server/               # コンテナ内 HTTP サーバー（コンテナ契約の実装）
        ├── deploy/               # Agent Runtime への作成・更新・問い合わせ・削除
        └── tests/
```

## 責務の境界

| ディレクトリ | 持つもの | 持たないもの |
| --- | --- | --- |
| `infra/terraform` | エージェント間で共有し、変更頻度の低いリソース | Agent Runtime リソース本体 |
| `agents/<name>/deploy` | Agent Runtime リソースのライフサイクル（作成・更新・削除） | API 有効化、IAM |
| `agents/<name>/sample_agent` | エージェントの振る舞い（プロンプト、ツール、モデル） | HTTP、デプロイの知識 |
| `agents/<name>/server` | Agent Runtime のコンテナ契約 | エージェントの振る舞い |

Agent Runtime リソースを Terraform で管理しない理由は、コードを変えるたびに作り直す対象であり、アプリのデプロイと同じ周期で動くからである。Terraform に入れると、アプリの変更のたびに `terraform apply` が必要になる。

## エージェントを増やすとき

`agents/sample_agent` を複製して `agents/<new_agent>` を作り、パッケージ名と `AGENT_DISPLAY_NAME` を変える。共有インフラ（API、ランタイム用 SA）はそのまま使える。エージェントごとに権限を分けたくなった時点で、Terraform の SA をエージェント単位の `for_each` に変える。
