"""Scenarios (REQ-FLT-01). Each one injects, and later recovers, one failure."""

from __future__ import annotations

from dataclasses import dataclass

from expense.common import faults

A2A_DELAY_SECONDS = 6.0
A2A_TIMEOUT_SECONDS = 3.0
FLAKY_PROBABILITY = 0.3
FLAKY_TRIALS = 20


@dataclass(frozen=True)
class Scenario:
    name: str
    description: str
    faults: tuple[faults.Fault, ...] = ()
    kills: str | None = None  # a specialist process to stop
    local: bool = True
    revokes_token: bool = False  # auth_denied: the specialists stop accepting the caller's token
    trials: int = 1  # how many times each use case is asked while the failure is active


SCENARIOS = {
    s.name: s
    for s in (
        Scenario("specialist_down", "専門エージェント（status_agent）の停止", kills="status_agent"),
        Scenario(
            "model_429",
            "モデル呼び出しのレート制限エラー",
            faults=(faults.Fault(faults.POINT_MODEL, "rate_limit"),),
        ),
        Scenario(
            "session_store_unavailable",
            "セッションの保存先の利用不可",
            faults=(faults.Fault(faults.POINT_SESSION_STORE, "error"),),
        ),
        Scenario(
            "a2a_timeout",
            "A2A 呼び出しのタイムアウト",
            faults=(faults.Fault(faults.POINT_A2A_SERVER, "delay", seconds=A2A_DELAY_SECONDS),),
        ),
        Scenario(
            "model_flaky",
            f"モデル呼び出しの一部（{int(FLAKY_PROBABILITY * 100)}%）がレート制限エラー",
            faults=(faults.Fault(faults.POINT_MODEL, "rate_limit", probability=FLAKY_PROBABILITY),),
            trials=FLAKY_TRIALS,
        ),
        Scenario(
            "session_write_error",
            "セッションの保存先で、書き込み（append_event）だけが失敗",
            faults=(faults.Fault(faults.POINT_SESSION_STORE, "error", target="append_event"),),
        ),
        Scenario(
            "session_write_lost",
            "セッションの保存先で、書き込みがエラーなしで失われる",
            faults=(faults.Fault(faults.POINT_SESSION_STORE, "drop", target="append_event"),),
        ),
        Scenario(
            "auth_denied",
            "呼び出し権限の剥奪（ローカル：専門エージェントが呼び出し元のトークンを受け付けなくなる）",
            revokes_token=True,
        ),
    )
}
