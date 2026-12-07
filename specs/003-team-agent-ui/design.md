# 003 設計（案）

## 構成

| 部品 | 使うもの | 役割 |
| --- | --- | --- |
| 画面と中継 API | Cloud Run | ログイン後の操作を受け、権限を判定してエージェントを呼ぶ |
| 認証 | Identity Platform（メールとパスワード） | テスト用アカウントのトークンを発行する |
| 所属と権限の表 | Firestore | 利用者、チーム、役割、呼べるエージェント |
| エージェント | Agent Runtime 1 台（Sessions、Memory Bank） | 002 の orchestrator と専門エージェント（同じプロセスのサブエージェント構成） |

## 判定する場所

権限の判定は中継 API で行う。Agent Runtime は中継 API のサービスアカウントだけが呼べるようにし、利用者からは直接呼べないようにする。

## 会話の持ち主と発言者

ADK のセッションは `user_id` と対で管理される（記事 1）。`user_id` に「チームと役割」の ID を使う。発言者は別の項目で持つ。

## 本人の ID の渡し方

中継 API は、検証済みのトークンから決めた本人の ID を、会話の `user_id`（組の ID）とは別にエージェントへ渡す。`status_agent` はこの ID で申請を絞る。利用者の入力とモデルの出力からは、この ID を決めない。

渡し方は、発言 1 回ごとの `state_delta` の `temp:actor_id` と `temp:allowed_agents` とする。`temp:` の状態はセッションに保存されず、同じ会話を複数人が同時に使っても混ざらない。発言者は `run_config.custom_metadata` で発言のイベントに記録する（REQ-SES-06）。

## 呼べるエージェントの範囲

会話の持ち主の役割で決める（REQ-AGT-03）。上位の権限を使う操作は、上位の会話で行う。比較のために、表示だけで隠す版を先に作って測る（REQ-AGT-04）。この版はテストのデータだけで使う。中継 API の `AGENT_GATE=ui_only` がこの版である。

制限は呼び出し時の判定で行う（U-2 の決定）。orchestrator の `before_tool_callback` が、`temp:allowed_agents` にない専門エージェントの呼び出しを拒否する。値がないときはすべて拒否する。ツール構成は変えないので、デプロイは 1 つで済み、拒否は会話の記録に残る。呼べる範囲は、会話の持ち主の権限と発言者の権限の共通部分とする。

### この制限で防げないもの

経理は一般と管理者の両方が `status_agent` を使える。管理者が経理の一般の会話で自分の申請を尋ねると、結果は共有の履歴に残り、一般の利用者が読める。REQ-AGT-03 は呼べる専門エージェントを揃えるが、本人のデータで絞る応答が共有されることは防がない。

## 実装の場所

| 要件 | 場所（`shared/expense/`） |
| --- | --- |
| REQ-AUT、SES、中継 API | `web/app.py`、`expense/team/backend.py` |
| REQ-SES、AGT、CHG の判定 | `expense/team/authz.py` |
| REQ-AGT-01〜03 の拒否 | `expense/team/agent.py` |
| 画面 | `web/static/index.html` |

## 費用の見積もり（1 回の検証、2026-12-08 に公式の単価ページで確認）

| 項目 | 単価と無料枠 | 前提 | 見込み |
| --- | --- | --- | --- |
| Agent Runtime | 0.085 USD / vCPU 時間、0.009 USD / GiB 時間 | 1 台（1 vCPU、2 GiB）が 3 時間動き続けた場合 | 0.31 USD |
| Gemini 3.5 Flash-Lite（global） | 100 万トークンあたり入力 0.30 USD、出力 2.50 USD | 300 リクエスト、入力計 40 万、出力計 3 万トークン | 0.20 USD |
| Sessions、Memory Bank | 読み取り 300 万回、書き込み 100 万回ごとに 0.085 USD。保存 0.30 USD / GiB 月 | 数百回、数 MB | 0.01 USD 未満 |
| Cloud Run（リクエスト課金） | 月 18 万 vCPU 秒、36 万 GiB 秒、200 万リクエストまで無料 | 利用者 5 人 | 0 USD |
| Identity Platform（メール） | 月間 5 万人まで無料 | 5 人 | 0 USD |
| Firestore | 1 日に読み取り 5 万、書き込み 2 万まで無料（プロジェクトに 1 データベース） | 数百回 | 0 USD |
| Cloud Build、Artifact Registry | 月 2,500 ビルド分、0.5 GiB まで無料 | 数回のビルド | 0 USD（超えても 0.1 USD 未満） |

合計は約 0.5 USD（150 円/USD で約 80 円）。上限の目安は約 170 円。請求の実績はこの見積もりに含まない。

## 決定と残る未決事項

- U-2：呼び出し時の判定（上記）。
- U-4：Cloud Run、Identity Platform、Firestore は、この検証の量なら無料枠に収まる。
- 専門エージェントを A2A で分けた構成は、この仕様では測らない。`temp:` の状態は A2A の先へ渡らないので、分ける場合は本人の ID の渡し方を別に設計する。

## 未検証事項（クラウドで確かめる）

- Agent Runtime の REST 呼び出しで、`state_delta` と `run_config.custom_metadata` が `AdkApp` まで届くか。
- `VertexAiSessionService` が、`custom_metadata` を保存して返すか。
- Memory Bank の記憶が `user_id`（組の ID）で分かれるか。
