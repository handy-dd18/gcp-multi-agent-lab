# 記事 3：障害注入の予測と実測：タスク

結果は `results/` に保存する（REQ-PUB-02）。実行の前に、予測を `predictions/` に書いてコミットする。
クラウド確認の前に、`make tmp-check` で一時リソースが残っていないことを確かめる。記事は、`zenn-content` で、ブランチ `article/gcp-multi-agent-03-fault-injection` を作成してから書く。

- [x] T-15 障害注入 5 シナリオ × ユースケース 5 件を、予測してから実行する（FLT-01〜04）
  - 完了条件：予測と実測の比較表がある。`silent_wrong` と `hang` の件数を数えてある
  - 結果：ローカルの 4 シナリオ × 5 ユースケース = 20 件。予測（`predictions/`、コミット `e8ebb34`）は、20 件すべて一致した。`silent_wrong` は 0 件、`hang` は 0 件（予測も 0、0）。復旧後は、すべて正常に戻った。`auth_denied` はクラウド（T-22）。実行：`shared/expense` で `uv run python -m experiments.cli --article ../../articles/03-fault-injection run <シナリオ>`、表は `report`
  - 所感：全件一致は、記事の材料としては弱い。原因は、(1) 障害が「全部が必ず失敗する」か「必ず遅れる」の二択で、失敗が大きく表に出る、(2) スタブモデルは単純で、実モデルのような「それらしい誤答」をしない、の 2 点と考える。`silent_wrong` を見つけるには、確率的な障害（`probability`）、保存先の一部の操作だけの失敗、実モデルでの確認（T-17）が要る。ここから先は、あなたに方針を確認する
  - 補足：エラーの文面（`ClientError: 429 ...`）が、そのままユーザーの応答に出る。この検証の呼び出し側（ハーネス）が例外を文字にしているため。業務では、利用者に見せる文面と、内部の記録を分ける必要がある
- [ ] T-15a 確率的な障害：モデル呼び出しの 30% がレート制限になるとき、各ユースケースを 20 回ずつ聞く（スタブ）
  - 完了条件：ユースケースごとの成功率の予測と実測、`silent_wrong` と `hang` の件数がある
  - 予測：`predictions/model_flaky.yaml`、`_summary_t15ab.yaml`
- [ ] T-15b 保存先の一部の操作だけの失敗：書き込み（append_event）だけが失敗する場合と、書き込みがエラーなしで失われる場合（スタブ）
  - 完了条件：2 シナリオ × 5 ユースケースの予測と実測の比較表がある。失われる場合に `silent_wrong` が出るかを確かめてある
  - 予測：`predictions/session_write_error.yaml`、`session_write_lost.yaml`。注入の追加：障害の種類 `drop`（書き込みを捨てる）と、セッションの保存先の操作ごとの `target`
  - 実行：`EXPERIMENT_MAX_CALLS=120 uv run python -m experiments.cli --article ../../articles/03-fault-injection run <シナリオ>`
- [ ] T-17 スタブモデルと実モデルで、障害注入の分類が一致するかを確かめる（U-12）
  - 完了条件：不一致の項目の一覧がある。実モデルでの実行は `MAX_CALLS` の範囲内で行う
- [ ] T-32 記事 3：障害注入の予測と実測（T-15、T-17）
  - 完了条件：同上。予測のコミットが、実測より前であることを履歴で示す
  - 下書き（2026-12-03）：`zenn-content` の `articles/gcp-multi-agent-03-fault-injection.md`（main、`published: false`）。T-15 のローカルの結果だけを書いてある。`auth_denied`（T-22）と実モデル（T-17）は未確認。全件一致の扱いは、方針が決まったら書き直す
