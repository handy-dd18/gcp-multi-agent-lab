# 記事 3：障害注入の予測と実測：タスク

結果は `results/` に保存する（REQ-PUB-02）。実行の前に、予測を `predictions/` に書いてコミットする。
クラウド確認の前に、`make tmp-check` で一時リソースが残っていないことを確かめる。記事は、`zenn-content` で、ブランチ `article/gcp-multi-agent-03-fault-injection` を作成してから書く。

- [x] T-15 障害注入 5 シナリオ × ユースケース 5 件を、予測してから実行する（FLT-01〜04）
  - 完了条件：予測と実測の比較表がある。`silent_wrong` と `hang` の件数を数えてある
  - 結果：ローカルの 4 シナリオ × 5 ユースケース = 20 件。予測（`predictions/`、コミット `e8ebb34`）は、20 件すべて一致した。`silent_wrong` は 0 件、`hang` は 0 件（予測も 0、0）。復旧後は、すべて正常に戻った。`auth_denied` はクラウド（T-22）。実行：`shared/expense` で `uv run python -m experiments.cli --article ../../articles/03-fault-injection run <シナリオ>`、表は `report`
  - 所感：全件一致は、記事の材料としては弱い。原因は、(1) 障害が「全部が必ず失敗する」か「必ず遅れる」の二択で、失敗が大きく表に出る、(2) スタブモデルは単純で、実モデルのような「それらしい誤答」をしない、の 2 点と考える。`silent_wrong` を見つけるには、確率的な障害（`probability`）、保存先の一部の操作だけの失敗、実モデルでの確認（T-17）が要る。ここから先は、あなたに方針を確認する
  - 補足：エラーの文面（`ClientError: 429 ...`）が、そのままユーザーの応答に出る。この検証の呼び出し側（ハーネス）が例外を文字にしているため。業務では、利用者に見せる文面と、内部の記録を分ける必要がある
- [x] T-15a 確率的な障害：モデル呼び出しの 30% がレート制限になるとき、各ユースケースを 20 回ずつ聞く（スタブ）
  - 完了条件：ユースケースごとの成功率の予測と実測、`silent_wrong` と `hang` の件数がある
  - 予測：`predictions/model_flaky.yaml`、`_summary_t15ab.yaml`（コミット `7baebc3`）
  - 結果（2026-12-06）：同じ測定を 4 回行い（1 回 100 件、計 400 件）、ユースケースごとに 80 回を集計した。成功率の実測（予測）は、UC-1 0.28（0.24）、UC-2 0.26（0.24）、UC-3 0.13（0.12）、UC-4 0.56（0.49）、UC-5 0.43（0.49）。1 回目だけの UC-1 は 0.50 で予測と離れたが、2〜4 回目は 0.10〜0.25 で、標本が小さいための揺れ。`silent_wrong` は 0 件、`hang` は 0 件（予測も 0、0）。UC-3 の `degraded` は 13 件。専門エージェントのモデルだけが失敗した回は、`{"result": "Agent execution failed. (error_id: ...)"}` が成功の形で orchestrator に返り、orchestrator はそれをそのまま整形して答える。分類は、この文面の `failed` で `error` と判定した。この文面に失敗を示す語がなければ `silent_wrong` になる（分類が語に依存している）
- [x] T-15b 保存先の一部の操作だけの失敗：書き込み（append_event）だけが失敗する場合と、書き込みがエラーなしで失われる場合（スタブ）
  - 完了条件：2 シナリオ × 5 ユースケースの予測と実測の比較表がある。失われる場合に `silent_wrong` が出るかを確かめてある
  - 予測：`predictions/session_write_error.yaml`、`session_write_lost.yaml`。注入の追加：障害の種類 `drop`（書き込みを捨てる）と、セッションの保存先の操作ごとの `target`
  - 結果（2026-12-06）：`session_write_error` は 5 件とも `error`（予測 5 件とも一致）。`session_write_lost` は 5 件とも `hang`（予測は 5 件とも `error` で、5 件とも不一致）。`silent_wrong` は 0 件。原因は、書き込みが失われると、モデルへの入力（履歴）が空のままで、規程の担当を呼ぶ→結果を受けても入力に残らない→また呼ぶ、を繰り返すこと。1 プロセスで実行した確認（`experiments/probe_lost_write.py`）では、ADK の LLM 呼び出しの上限（500 回）で `LlmCallsLimitExceededError` になった（orchestrator 500 回、policy_agent 1000 回）。別プロセス（A2A）の構成では、上限に達する前に問い合わせの待ち時間（10 秒）が来て `hang` になる（所要時間は 16〜18 秒で、10 秒を超えた理由は未確認）。復旧後は正常に戻った
  - 実行：`EXPERIMENT_MAX_CALLS=120 uv run python -m experiments.cli --article ../../articles/03-fault-injection run <シナリオ>`
- [x] T-15c `auth_denied` のローカル版：専門エージェントが呼び出し元のトークンを受け付けなくなる（スタブ）
  - 完了条件：5 ユースケースの予測と実測の比較表がある。403 の失敗が利用者にどう見えるかを記録してある
  - 結果（2026-12-06）：5 件とも予測と一致（UC-1〜3 は `error`、UC-4、5 は `success`）。`silent_wrong` は 0 件、`hang` は 0 件。復旧後は正常に戻った。応答の文面は `A2A request failed: HTTP Error 403: Client error '403 Forbidden' ...` で、`failed` を含むので `error` と判定された。専門エージェントの失敗は、他の障害と同じく、成功の形のツール結果として orchestrator に返る。所要時間は 0.1 秒で、拒否は即座に分かる
  - 予測（コミット `f89c398`）：`predictions/auth_denied.yaml`、`_summary_t15c.yaml`。注入：専門エージェントのサーバーにトークン検証（`A2A_ACCEPTED_TOKENS_FILE`）を足し、受け付けるトークンのファイルを空にする。エージェントカードの取得（GET）は認証しない
- [ ] T-22c `auth_denied` のクラウド版（記事 3 で実施。記事 4 の T-22 とは別のリソース）
  - 完了条件：呼び出し元のサービスアカウントのロールを外す→呼ぶ→戻す→呼ぶ、の失敗の形、効くまでの遅延、復旧までの時間を記録し、削除を確認してある
  - 資源：`infra/` の Terraform（`a03-fault-*` のサービスアカウント 2 つ、カスタムロール `a03FaultInvokerV1`）。`terraform plan` は 12 件の追加（確認済み）。作成・デプロイは、承認と go のあと。削除後 7 日はカスタムロール ID を再利用できない
  - A2A の公開（U-7）：`shared/expense` には Dockerfile も、Agent Runtime のコンテナ契約（`/api/reasoning_engine` 系）のサーバーもなく、今すぐ A2A でデプロイする経路はない。実装すると大きな追加になるので、既存の `agents/sample_agent` をデプロイし、IAM の拒否が呼び出し側から見える形だけを測る（orchestrator 経由の経路は測らない。記事にもそう書く）。手順は `infra/README.md`、測定スクリプトは `agents/sample_agent/deploy/auth_denied_probe.py`（クラウドでは未実行）
  - 注意：デプロイの `.env` の既定値は共有の名前とサービスアカウントなので、`AGENT_DISPLAY_NAME=sample-agent-a03` などを環境変数で与える
- [x] T-17 スタブモデルと実モデルで、障害注入の分類が一致するかを確かめる（U-12）
  - 完了条件：不一致の項目の一覧がある。実モデルでの実行は `MAX_CALLS` の範囲内で行う
  - 計画：`--model gemini` で `specialist_down`、`a2a_timeout`、`session_store_unavailable` を実行する（`model_429` などモデル内の注入は実モデルでは行えない。`session_write_lost` は LLM 呼び出しを 500 回まで繰り返して費用が膨らむので行わない）。基準を先に 3 回測る。質問ごとの LLM 呼び出し上限は 20、待ち時間は 60 秒、`EXPERIMENT_MAX_CALLS=70`。モデルは既定の `gemini-3.5-flash-lite`。単価（公式の料金ページ、Agent Platform の Gemini 3.5 Flash-Lite、標準、global）：入力 0.30 ドル、出力（思考を含む）2.50 ドル／100 万トークン。非 global は約 10% 増。約 250 回の呼び出しで、入力 50 万、出力 7.5 万トークンなら約 0.34 ドル。上限の 5 倍でも約 1.7 ドルで、無料クレジット残高（約 4.7 万円）の範囲に収まる
  - 基準の測定（2026-12-06、障害なし、実モデル、3 回 × 5 件）：UC-2 と UC-4 は 3 回とも成功。UC-1 と UC-3 は答えの内容が正しいのに、規程番号（POL-002 など）を書かないので、番号で判定する分類が `silent_wrong` にした（分類の前提の問題）。UC-5（記憶）は 3 回中 2 回、「見つかりませんでした」と答えた（追加の 2 回も同じ）。スタブは決まった検索語を使うので通る。A2A のタイムアウト 3 秒は、実モデルの専門エージェントには短く、1 回タイムアウトした。このため、実モデル用に、期待する事実を内容にし（`REAL_USE_CASES_ALL`）、A2A のタイムアウトを 20 秒、注入する遅れを 25 秒にした
  - 予測と、その改訂の記録（記事に書く）：予測は、まず `f89c398` で、基準を測る前に書いた（`real_*.yaml` と `_summary_t17.yaml`。UC-5 は `success`、判定の前提は規程番号とスタブと同じ、A2A のタイムアウトは 3 秒、遅れは 6 秒）。次に、基準（障害なし、3 回）の結果を見てから、障害の測定の前の `cd92700` で改訂した。改訂の理由は 3 つ：(1) 実モデルは規程番号を書かず、番号で判定すると正しい答えが `silent_wrong` になるので、期待する事実を内容にした、(2) UC-5 は障害がなくても記憶を引けない回が多いので、予測を `error` にした、(3) A2A のタイムアウト 3 秒では実モデルの専門エージェントが終わらないので、20 秒（遅れは 25 秒）にした。改訂前の予測は `git show f89c398:articles/03-fault-injection/predictions/real_specialist_down.yaml` で読める。障害の測定（`real_*` の 3 シナリオ）は、すべて `cd92700` より後。予測ファイルは、測定のあとは書き換えていない
  - 結果（2026-12-06、実モデル `gemini-3.5-flash-lite`、リモート方式、1 シナリオ 15 件、計 45 件）：
    - 予測 15 件のうち 9 件が一致、6 件が不一致。`session_store_unavailable` は 5 件とも一致（`error`）。`specialist_down` は UC-2、UC-3、UC-5 が不一致、`a2a_timeout` は UC-1、UC-2、UC-5 が不一致
    - 不一致の内訳：自動分類が `silent_wrong` とした 4 件（`specialist_down` の UC-2、UC-3、`a2a_timeout` の UC-1、UC-2）は、読むと、失敗を利用者に伝えていた（例：「接続に失敗している」「タイムアウトしてしまいました」）。分類のエラー語（`failed`、`error`、`エラー`、`unavailable`、`見つかりません`、`RESOURCE_EXHAUSTED`）に「失敗」「タイムアウト」がなかっただけで、実際に誤りを隠した応答は 0 件。スタブでは `error`、`degraded` になる応答。残る 2 件は UC-5（記憶）で、実モデルの記憶の引き出しが回ごとに揺れる（基準だけでも `success`、`silent_wrong`、`error` が出た）ので、スタブとの比較に使えない
    - UC-5 は、実モデルでは、規程の専門エージェントにも問い合わせることがある（`a2a_timeout` の UC-5 は、規程の担当と連絡が取れないと答え、44 秒かかった）。スタブでは orchestrator だけで答える
    - 参考（結果を見てからの再分類。判定の語に「失敗」「タイムアウト」などを足した場合）：4 件は `error`、`degraded` に変わり、`silent_wrong` は 0 件になる。ただし、語を足した判定は粗く、UC-5 の正しい答えの「確認できませんでした」で `degraded` と判定する副作用がある。測定の分類は変えていない
    - 復旧後は、UC-1〜4 が 3 シナリオとも `success` に戻った。「復旧後に正常へ戻ったか」が「いいえ」になるのは、UC-5 が基準でも不安定なため
    - 費用：実績は請求画面で確認する（反映に遅れがあるので、後で追記する）。呼び出しの数からの推定は、基準 15 件、追加の確認 10 件、障害 45 件の計約 70 件で、約 0.5 ドル（約 75 円）以内
  - 予測：`predictions/real_*.yaml`（基準の測定の後、障害の測定の前に改訂）、`_summary_t17.yaml`
- [ ] T-32 記事 3：障害注入の予測と実測（T-15、T-17）
  - 完了条件：同上。予測のコミットが、実測より前であることを履歴で示す
  - 下書き（2026-12-03）：`zenn-content` の `articles/gcp-multi-agent-03-fault-injection.md`（main、`published: false`）。T-15 のローカルの結果だけを書いてある。`auth_denied`（T-22）と実モデル（T-17）は未確認。全件一致の扱いは、方針が決まったら書き直す
