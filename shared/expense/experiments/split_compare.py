"""T-14: the same specialists called in-process (sub_agents) and over A2A (remote)."""

from __future__ import annotations

import asyncio
import json
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import yaml

from expense.common import faults

from .classify import classify
from .runner import ASK_TIMEOUT_SECONDS, CallLimitExceeded, max_calls
from .scenarios import Scenario
from .system import LocalSystem
from .usecases import USE_CASES

REPEATS = 7
SLOW_SECONDS = 6.0
TARGET = "status_agent"
SCENARIOS = {
    "specialist_error": Scenario(
        "specialist_error",
        "status_agent のモデルがエラー",
        faults=(faults.Fault(faults.POINT_MODEL, "error", target=TARGET),),
    ),
    "specialist_slow": Scenario(
        "specialist_slow",
        "status_agent のモデルが 6 秒遅れる",
        faults=(faults.Fault(faults.POINT_MODEL, "delay", seconds=SLOW_SECONDS, target=TARGET),),
    ),
    "specialist_down": Scenario("specialist_down", "status_agent のプロセスの停止", kills=TARGET),
}


class Budget:
    def __init__(self) -> None:
        self.limit, self.calls = max_calls(), 0

    def take(self) -> None:
        if self.calls >= self.limit:
            raise CallLimitExceeded(f"limit {self.limit} reached")
        self.calls += 1


async def _ask(system: LocalSystem, use_case, budget: Budget) -> dict:
    budget.take()
    begin = time.monotonic()
    try:
        text = await asyncio.wait_for(system.ask(use_case), ASK_TIMEOUT_SECONDS)
    except TimeoutError:
        text = None
    except Exception as exc:
        text = f"error: {type(exc).__name__}: {exc}"
    seconds = time.monotonic() - begin
    cls = classify(text, use_case.expect, timed_out=text is None)
    return {"use_case": use_case.id, "classification": cls, "seconds": seconds}


async def measure_mode(mode: str, budget: Budget) -> dict:
    out: dict = {"latency": {}, "scenarios": {}}
    with LocalSystem(mode) as system:
        for uc in USE_CASES:
            times = [(await _ask(system, uc, budget))["seconds"] for _ in range(REPEATS)]
            out["latency"][uc.id] = statistics.median(times)
        for name, scenario in SCENARIOS.items():
            if scenario.kills and mode != "remote":
                continue
            await system.inject(scenario)
            try:
                out["scenarios"][name] = [await _ask(system, uc, budget) for uc in USE_CASES]
            finally:
                await system.recover(scenario)
    return out


async def measure_all() -> dict:
    budget = Budget()
    result = {m: await measure_mode(m, budget) for m in ("sub_agents", "remote")}
    result["calls"] = budget.calls
    return result


def run(article: Path) -> Path:
    data = {"started_at": datetime.now(UTC).isoformat(), **asyncio.run(measure_all())}
    out = article / "results"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"split_compare-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _obs(data: dict, mode: str, scenario: str, uc: str) -> dict | None:
    rows = data[mode]["scenarios"].get(scenario, [])
    return next((r for r in rows if r["use_case"] == uc), None)


def _cell(row: dict | None) -> str:
    return "（適用外）" if row is None else f"{row['classification']}（{row['seconds']:.1f} 秒）"


def _match(predicted: str, row: dict | None) -> str:
    if row is None:
        return "-"
    return "○" if str(predicted).split("（")[0].strip() == row["classification"] else "×"


def report(article: Path) -> str:
    files = sorted((article / "results").glob("split_compare-*.json"))
    if not files:
        return "（結果がありません）\n"
    data = json.loads(files[-1].read_text(encoding="utf-8"))
    pred = yaml.safe_load((article / "predictions" / "split_compare.yaml").read_text("utf-8"))
    items = pred["items"]
    sub, rem = data["sub_agents"]["latency"]["UC-1"], data["remote"]["latency"]["UC-1"]
    l1_ok = sub < 0.05 and 0.05 <= rem < 1.0
    lines = ["| 項目 | 予測 | 実測 | 一致 |", "| --- | --- | --- | --- |"]
    lines.append(
        f"| L-1 UC-1 の応答時間（中央値） | {items['L-1']['prediction']} "
        f"| sub_agents {sub:.3f} 秒、remote {rem:.3f} 秒 | {'○' if l1_ok else '×'} |"
    )
    rows = [
        ("E-1", "specialist_error", "UC-1"),
        ("E-2", "specialist_error", "UC-2"),
        ("E-3", "specialist_error", "UC-3"),
        ("S-1", "specialist_slow", "UC-2"),
        ("S-2", "specialist_slow", "UC-3"),
        ("D-1", "specialist_down", "UC-1"),
    ]
    for item, scenario, uc in rows:
        for mode in ("sub_agents", "remote"):
            predicted = items[item]["prediction"].get(mode)
            if predicted is None:
                continue
            row = _obs(data, mode, scenario, uc)
            lines.append(
                f"| {item} {scenario} {uc}（{mode}） | {predicted} | {_cell(row)} "
                f"| {_match(predicted, row)} |"
            )
    lines += ["", f"呼び出し回数：{data['calls']}"]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    article = Path(__file__).resolve().parents[3] / "articles" / "02-split-unit"
    if sys.argv[1:] == ["run"]:
        print(run(article))
    elif sys.argv[1:] == ["report"]:
        print(report(article), end="")
    else:
        raise SystemExit("usage: python -m experiments.split_compare run|report")
