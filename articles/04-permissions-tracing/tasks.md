# 記事 4：権限の分離とトレース：タスク

結果は `results/` に保存する（REQ-PUB-02）。実行の前に、予測を `predictions/` に書いてコミットする。
クラウド確認の前に、`make tmp-check` で一時リソースが残っていないことを確かめる。記事は、`zenn-content` で、ブランチ `article/gcp-multi-agent-04-permissions-tracing` を作成してから書く。

- [ ] T-22 サービスアカウントを、エージェント単位に分ける（CLD-02）
  - 完了条件：`terraform plan` で、エージェントごとの SA とロールが出る。ロールを外したときの失敗の仕方を記録する（`auth_denied`）
- [ ] T-23 Cloud Trace で、一つの問い合わせを一本のトレースで追えるかを確かめる（CLD-03）
  - 完了条件：トレースの画面の確認結果を、識別子を消して記録する
- [ ] T-26 Agent Gateway が使えるかを確認する（U-10）
  - 完了条件：結果を design.md に書く。使えれば、記事 4 の付録の材料にする
- [ ] T-33 記事 4：権限の分離とトレース（T-22、T-23、T-26）
  - 完了条件：同上。連載全体の「業務での考慮点」のチェックリストを含む
  - 下書き（2026-12-03）：`zenn-content` の `articles/gcp-multi-agent-04-permissions-tracing.md`（main、`published: false`）。何も測っていないので、計画の表だけの骨組み
