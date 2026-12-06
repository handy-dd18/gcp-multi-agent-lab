"""T-14: the same specialists called in-process (sub_agents) and over A2A (remote)."""

from __future__ import annotations

import asyncio
import json
import statistics
import sys
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import yaml

from expense.common import faults

from .classify import ERROR_MARKERS, REAL_ERROR_MARKERS, classify
from .runner import ASK_TIMEOUT_SECONDS, CallLimitExceeded, max_calls
from .scenarios import Scenario
from .system import LocalSystem
from .usecases import REAL_USE_CASES_ALL, USE_CASES

REPEATS = 7
SLOW_SECONDS = 6.0
TARGET = "status_agent"
# A real model needs seconds per call. Keep the stub run's relations: the delay is longer than
# the A2A timeout, and two delayed calls exceed the limit of one question.
REAL_REPEATS = 3
REAL_SLOW_SECONDS = 25.0
REAL_A2A_TIMEOUT_SECONDS = 20.0
REAL_ASK_TIMEOUT_SECONDS = 45.0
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


async def _ask(system: LocalSystem, use_case, budget: Budget, real: bool) -> dict:
    budget.take()
    begin = time.monotonic()
    try:
        limit = REAL_ASK_TIMEOUT_SECONDS if real else ASK_TIMEOUT_SECONDS
        text = await asyncio.wait_for(system.ask(use_case), limit)
    except TimeoutError:
        text = None
    except Exception as exc:
        text = f"error: {type(exc).__name__}: {exc}"
    seconds = time.monotonic() - begin
    markers = REAL_ERROR_MARKERS if real else ERROR_MARKERS
    cls = classify(text, use_case.expect, timed_out=text is None, markers=markers)
    return {"use_case": use_case.id, "classification": cls, "seconds": seconds, "text": text}


async def measure_mode(mode: str, budget: Budget, real: bool = False) -> dict:
    out: dict = {"latency": {}, "scenarios": {}, "normal": []}
    cases = REAL_USE_CASES_ALL[:3] if real else USE_CASES
    options = (
        {"model_backend": "gemini", "max_llm_calls": 6, "a2a_timeout": REAL_A2A_TIMEOUT_SECONDS}
        if real
        else {}
    )
    with LocalSystem(mode, **options) as system:
        for uc in cases:
            rows = [
                await _ask(system, uc, budget, real)
                for _ in range(REAL_REPEATS if real else REPEATS)
            ]
            out["latency"][uc.id] = statistics.median(r["seconds"] for r in rows)
            out["normal"] += rows
        for name, scenario in SCENARIOS.items():
            if scenario.kills and mode != "remote":
                continue
            if real:
                scenario = replace(
                    scenario,
                    faults=tuple(
                        replace(f, seconds=REAL_SLOW_SECONDS) if f.kind == "delay" else f
                        for f in scenario.faults
                    ),
                )
            await system.inject(scenario)
            try:
                out["scenarios"][name] = [await _ask(system, uc, budget, real) for uc in cases]
            finally:
                await system.recover(scenario)
    return out


async def measure_all(real: bool = False) -> dict:
    budget = Budget()
    result = {m: await measure_mode(m, budget, real) for m in ("sub_agents", "remote")}
    result["calls"] = budget.calls
    return result


def run(article: Path, real: bool = False) -> Path:
    data = {"started_at": datetime.now(UTC).isoformat(), **asyncio.run(measure_all(real))}
    out = article / "results"
    out.mkdir(parents=True, exist_ok=True)
    prefix = "real_" if real else ""
    path = out / f"{prefix}split_compare-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}.json"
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
    elif sys.argv[1:] == ["run", "--model", "gemini"]:
        print(run(article, real=True))
    elif sys.argv[1:] == ["report"]:
        print(report(article), end="")
    else:
        raise SystemExit("usage: python -m experiments.split_compare run [--model gemini]|report")
