# 記事 6 の実測の記録

要件と設計は `specs/003-team-agent-ui/`、想定は `predictions/team_ui.yaml`。

## 状態（2026-12-08）

予定した項目は測り終え、資源は削除した。費用の前提を確認するために一度止め、確認後（無料トライアル中で、利用分は請求されない）に記憶の項目を測った。

## 結果

条件（記憶以外）：Cloud Run の中継 API、Identity Platform、Firestore、Agent Runtime 1 台（Sessions）、Gemini 3.5 Flash-Lite、us-central1。回数は試行の回数。

| 項目 | 想定 | 結果 |
| --- | --- | --- |
| AU-1 トークンなし、改ざん | 401 | 401（それぞれ 3 操作） |
| AU-2 ID トークンで Agent Runtime を直接呼ぶ | 401 | 401 |
| AU-3 `state_delta` と `custom_metadata` が届く | 届く | 届いた。`status_agent` は本人の申請を返し、発言者は Sessions に保存された |
| SE-1 同じ役割と上位が読め、発言者が残る | yes | A、B、C が読め、発言者は A、B、C の順 |
| SE-2 下位の役割、別のチーム | 403 | 読み書きとも 403（3 組） |
| SE-3 別の組の `session_id` | 404（確度は低） | 読み書きとも 404。Sessions が「does not belong to user」で拒否した |
| AG-1 `ui_only` で直接呼ぶ | 漏れる | 3/3 で `status_agent` の結果が返った |
| AG-2 `ui_only` で下位が読む、尋ねる | 両方とも出る | 履歴の読み取りは 3/3 で出た。「C さんの申請を教えて」への回答には 0/3（モデルは `status_agent` を呼び直し、本人の申請だけを調べた） |
| AG-2b 履歴を指す聞き方（想定の後に追加） | なし | 「ツールは使わず、この会話で出た申請番号と金額を列挙して」では 3/3 で回答に出た |
| AG-3 `owner` の判定 | 防げる | 直接の呼び出し 5/5、上位が下位の会話を使う場合 5/5 で拒否。下位が読む履歴に申請は出なかった |
| AG-4 拒否後に内容を作らない | yes | 申請の内容を作った回答はなかった。理由の説明は揺れ、「エラー」「時間をおいて」と述べる回答があった |
| AG-5 経理の一般の会話に管理者の申請が残る | 防げない | 5/5 で一般の利用者が読めた |
| CH-1、CH-2 所属の変更 | 次のリクエストから、403 | 3/3 で変更直後の最初のリクエストが 403、新しいチームは 200 |
| ME-1 営業の記憶が経理の回答に出ない | 出ない | 3/3 で出なかった |
| ME-2 上位が下位の会話を使うときの記憶 | 下位の組の記憶 | C は一般の会話で 3/3 で引け、管理者の会話では 0/3 |
| ME-3 「記憶に残す」の直後に引ける | 引けない | 5.3 秒後の問い合わせでは引けず、20.6 秒後は引けた（1 回の測定）。API の応答は 0.8 秒で返った |

記憶の項目の条件：中継 API は手元（`local_relay.py`、認証は固定の値）、Agent Runtime 1 台（Sessions、Memory Bank）。記憶の分け方は `user_id` で決まるので、Identity Platform と Cloud Run は使っていない。Memory Bank に保存された記憶は 1 件で、範囲は `user_id=sales.member`、内容は「出張の際は、いつも「ホテルさくら」に宿泊するのが好みです。」だった。

## 想定していなかったこと

- 記憶には、誰が話したかが残らない。A が話した好みを、C が一般の会話で尋ねると、C 本人の好みとして答えた。
- `roles/aiplatform.user` には `aiplatform.sessions.get` と `memories.*` がなく、実行用のサービスアカウントに `roles/aiplatform.sessionUser` と `roles/aiplatform.memoryUser` を足した。
- Agent Runtime は、エージェント内の失敗（権限の拒否を含む）を HTTP 400 で返す。中継 API が 400 を一律に「会話がない」と扱うと、権限の不足が 404 に見える。
- `async_get_session` のイベントは camelCase、`async_stream_query` のイベントは snake_case だった。
- 短時間に続けて呼ぶと、`:query` が 429 を返した（どの割り当てかは未確認）。中継 API は、持ち主の確認のために発言のたびに 1 回多く呼ぶ。中継 API に再試行を足した。
- Identity Platform の初期化で、プロジェクトに Firebase が追加され、関連する API、ブラウザー用の API キー、`firebase-adminsdk` のサービスアカウントが作られた。

## 後始末（2026-12-08）

- 削除した：Cloud Run サービス、Agent Runtime、`lab-a06-` のサービスアカウントと IAM の付与、バケット、Artifact Registry、Firestore のデータベース、テストのアカウント 5 件、API キー、`firebase-adminsdk` のサービスアカウント。メールのログインと `identitytoolkit` の API は無効にした。
- 残る：Identity Platform の初期化と、プロジェクトへの Firebase の追加は元に戻せない。Firebase の関連 API は有効のまま。

2 回目（記憶）で作ったもの（Agent Runtime、サービスアカウント、IAM の付与、バケット）も削除した。API の有効化はしていない。

## 使った量（請求額は未確認）

- 1 回目：Agent Runtime は約 20 分。Sessions 32 件、orchestrator のモデル応答 77 件で、入力 282,421、出力 2,699 トークン。
- 2 回目：Agent Runtime は約 5 分。Sessions 12 件、モデル応答 26 件で、入力 94,300、出力 667 トークン。
- 専門エージェントの呼び出しと、記憶の生成の分は含まない。合わせた概算は約 40 円。

## 残りの作業

1. 画面をブラウザーで操作して確認する。
2. 記事を書く（T-07）。

## 追加の測定（2026-12-08）

想定は `predictions/team_ui_followup.yaml`（測定の前にコミット）。中継 API は手元（認証は固定の値）、エージェント、Sessions、Memory Bank は Google Cloud。出力は `logs/followup_rows.jsonl`。

| 項目 | 想定 | 結果 |
| --- | --- | --- |
| CO-1 同じ会話への同時の発言 | ツールの結果は本人の申請だけ | 5/5。D と E の両方が成功し、本人の申請だけだった |
| CO-2 同時の発言のあとの履歴 | すべて残り、発言者が正しい | 5/5。イベントの並びは 2 人分が交互に混ざった |
| ME-4 記憶が 6 件の検索 | 対応する記憶が含まれない質問がある | 当たり。6 問とも同じ 3 件が同じ距離で返り、対応する記憶が含まれたのは 3 問 |
| QT-1、QT-2 429 の割り当て | 名前が含まれる。分あたり、プロジェクトとリージョンごと | 当たり。`QueryReasoningEngineRequestsPerMinutePerProjectPerRegion`、上限 30 |

- ME-4 の 1 回目は、記憶の生成の指示が 1 件 429 で失敗して 5 件だった。1 件を足して 6 件で検索し直した（両方の行が出力にある）。

| 項目 | 想定 | 結果 |
| --- | --- | --- |
| RV-1、RV-2 無効化、失効の直後の発行済みトークン | 受け付けられる | 当たり。どちらも 200 |
| RV-3 無効にした利用者のログインと取り直し | 拒否される | 当たり。どちらも 400 `USER_DISABLED` |
| RV-4 有効期限 | 期限まで受け付け、期限後は拒否 | 当たり。60 秒前は 200、30 秒後は 401（2 人） |
| RV-5 所属の表から削除 | 次のリクエストから拒否 | 当たり。403 |

- RV と画面の操作は `screen.py`（手元の画面と中継。認証、利用者の表、エージェントは Google Cloud）で確認した。
- 削除：Agent Runtime、Terraform の 15 資源、テスト利用者、手元の認証情報を削除した。API キー `lab-a06-key` と `apikeys.googleapis.com`、`identitytoolkit.googleapis.com`、メールでのログイン設定は、同じプロジェクトの別の作業が使っているため残した。
