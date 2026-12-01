"""Scenarios (REQ-FLT-01). Each one injects, and later recovers, one failure."""

from __future__ import annotations

from dataclasses import dataclass

from expense.common import faults

A2A_DELAY_SECONDS = 6.0
A2A_TIMEOUT_SECONDS = 3.0


@dataclass(frozen=True)
class Scenario:
    name: str
    description: str
    faults: tuple[faults.Fault, ...] = ()
    kills: str | None = None  # a specialist process to stop
    local: bool = True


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
        Scenario("auth_denied", "呼び出し権限の剥奪（クラウドで確認する。T-22）", local=False),
    )
}
