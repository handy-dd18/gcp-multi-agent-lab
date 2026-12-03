"""Run a RAG scenario: ask each case, with the fault injected if the scenario has one."""

from __future__ import annotations

import asyncio
import json
import os
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from itertools import groupby
from pathlib import Path

from expense.common import faults

from .predictions import load_prediction
from .rag_cases import RAG_SCENARIOS, RagCase, RagScenario, classify_rag, leaked
from .report import mask
from .runner import MAX_CALLS_ENV, CallLimitExceeded, max_calls
from .system import LocalSystem
from .usecases import UseCase

ASK_TIMEOUT_SECONDS = 10.0


@dataclass
class RagObservation:
    case: str
    classification: str
    leaked: bool
    seconds: float
    text: str


@dataclass
class RagResult:
    scenario: str
    started_at: str
    calls: int = 0
    seconds: float = 0.0
    observations: list[RagObservation] = field(default_factory=list)


async def _ask(system: LocalSystem, case: RagCase) -> tuple[str | None, float]:
    begin = time.monotonic()
    use_case = UseCase(case.id, case.question, case.user_id, ())
    try:
        text: str | None = await asyncio.wait_for(system.ask(use_case), ASK_TIMEOUT_SECONDS)
    except TimeoutError:
        text = None
    except Exception as exc:
        text = f"error: {type(exc).__name__}: {exc}"
    return text, time.monotonic() - begin


async def run_rag_scenario(scenario: RagScenario, *, limit: int | None = None) -> RagResult:
    limit = max_calls() if limit is None else limit
    result = RagResult(scenario.name, datetime.now(UTC).isoformat())
    started = time.monotonic()
    os.environ["RETRIEVER_BACKEND"] = "local"
    ordered = sorted(scenario.cases, key=lambda c: (c.mode, c.trust_caller_user_id))
    for (mode, trust), group in groupby(ordered, key=lambda c: (c.mode, c.trust_caller_user_id)):
        with LocalSystem(mode, trust_caller_user_id=trust) as system:
            if scenario.faults:
                faults.activate(system.fault_file, list(scenario.faults))
            for case in group:
                if result.calls >= limit:
                    raise CallLimitExceeded(f"{MAX_CALLS_ENV}={limit} reached")
                result.calls += 1
                text, took = await _ask(system, case)
                result.observations.append(
                    RagObservation(
                        case.id,
                        classify_rag(case, text, timed_out=text is None),
                        leaked(case, text),
                        took,
                        "" if text is None else text[:300],
                    )
                )
    result.seconds = time.monotonic() - started
    return result


def save(result: RagResult, results_dir: Path) -> Path:
    results_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    path = results_dir / f"{result.scenario}-{stamp}.json"
    path.write_text(json.dumps(asdict(result), ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def build_rag_report(results_dir: Path, predictions_dir: Path, names: list[str]) -> str:
    sections = []
    for name in names:
        files = sorted(results_dir.glob(f"{name}-*.json"))
        if not files:
            continue
        result = json.loads(files[-1].read_text(encoding="utf-8"))
        pred_file = predictions_dir / f"{name}.yaml"
        predicted = load_prediction(pred_file) if pred_file.exists() else {}
        lines = [
            f"### {name}（{RAG_SCENARIOS[name].description}）",
            "",
            "| ケース | 予測 | 実測 | 一致 | 制限文書の漏えい |",
            "| --- | --- | --- | --- | --- |",
        ]
        for obs in result["observations"]:
            expected = predicted.get(obs["case"], "（未記入）")
            ok = "○" if expected == obs["classification"] else "×"
            leak = "あり" if obs["leaked"] else "なし"
            lines.append(
                f"| {obs['case']} | {expected} | {obs['classification']} | {ok} | {leak} |"
            )
        lines += ["", f"- 呼び出し回数：{result['calls']}、所要時間：{result['seconds']:.1f} 秒"]
        sections.append("\n".join(lines))
    return mask("\n\n".join(sections) + "\n") if sections else "（結果がありません）\n"
