# 記事の根拠にした出力

2026-12-08 の測定で残った出力。プロジェクト、ランタイム、セッションの ID と接続元のアドレスは伏せた。

| ファイル | 内容 |
| --- | --- |
| `0_pytest_team.txt` | 手元（スタブ）の権限判定のテスト。測定の後に、記事に載せるために実行し直した。警告の表示は止めた |
| `0_role_permissions.txt` | ロールに含まれる権限のうち、セッションと記憶に関するものを抜き出した出力 |
| `0_firebase_created.txt` | 監査ログと API キーの一覧のうち、Identity Platform の初期化で作られたものの行 |
| `1_measure_rows_before_roles.jsonl` | 権限を足す前の 1 件 |
| `1_runtime_403_sessions_get.txt` | 権限を足す前の Agent Runtime のログ（該当行を件数付きでまとめたもの） |
| `1_relay_cloud_errors.txt` | 中継 API を直す前の Cloud Run と Agent Runtime のエラーの集計と、保存されたイベント 3 件（長い行は取得時に途中で切っている） |
| `1-4_measure_rows.jsonl` | `measure.py` が 1 操作ごとに書いた行の全件。直す前の実行の行も含む |
| `4_local_relay.txt` | 記憶の測定で使った手元の中継 API のログ |
| `followup_rows.jsonl` | `followup.py`（同時の発言、記憶の検索、割り当て）の行の全件 |
| `revocation_rows.jsonl` | `revocation.py`（無効化、失効、有効期限）の行の全件 |
