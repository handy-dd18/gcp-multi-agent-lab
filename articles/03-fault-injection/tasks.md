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
- [ ] T-17 スタブモデルと実モデルで、障害注入の分類が一致するかを確かめる（U-12）
  - 完了条件：不一致の項目の一覧がある。実モデルでの実行は `MAX_CALLS` の範囲内で行う
- [ ] T-32 記事 3：障害注入の予測と実測（T-15、T-17）
  - 完了条件：同上。予測のコミットが、実測より前であることを履歴で示す
  - 下書き（2026-12-03）：`zenn-content` の `articles/gcp-multi-agent-03-fault-injection.md`（main、`published: false`）。T-15 のローカルの結果だけを書いてある。`auth_denied`（T-22）と実モデル（T-17）は未確認。全件一致の扱いは、方針が決まったら書き直す
