"""`python -m experiments.cli run <scenario>` and `... report` (T-11)."""

from __future__ import annotations

import argparse
import asyncio
import os
from dataclasses import replace
from pathlib import Path

from .report import build_report
from .runner import (
    ASK_TIMEOUT_SECONDS,
    REAL_MODEL_ASK_TIMEOUT_SECONDS,
    max_calls,
    run_scenario,
    save,
)
from .scenarios import A2A_TIMEOUT_SECONDS, SCENARIOS
from .system import LocalSystem
from .usecases import REAL_USE_CASES_ALL, USE_CASES_ALL

DEFAULT_ARTICLE = Path(__file__).resolve().parents[3] / "articles" / "03-fault-injection"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="experiments")
    parser.add_argument("--article", type=Path, default=DEFAULT_ARTICLE)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="inject a failure, ask, recover, and save the result")
    run.add_argument("scenario", choices=sorted(SCENARIOS))
    for p in (run, sub.add_parser("report", help="print the prediction vs measurement table")):
        p.add_argument(
            "--model",
            choices=("stub", "gemini"),
            default="stub",
            help="gemini: a real model (costs money; predictions/real_<scenario>.yaml)",
        )
    args = parser.parse_args(argv)

    results_dir = args.article / "results"
    prefix = "real_" if args.model == "gemini" else ""
    if args.command == "report":
        print(build_report(results_dir, args.article / "predictions", prefix=prefix), end="")
        return 0

    scenario = SCENARIOS[args.scenario]
    if not scenario.local:
        print(f"{scenario.name} は、ローカルでは実行できません（{scenario.description}）。")
        return 2
    prediction = args.article / "predictions" / f"{prefix}{scenario.name}.yaml"
    if not prediction.exists():
        print(f"予測がありません。先に {prediction} を書いて、コミットしてください。")
        return 2
    print(f"呼び出し回数の上限：{max_calls()}（環境変数 EXPERIMENT_MAX_CALLS）")
    real = args.model == "gemini"
    a2a_timeout = (
        float(os.environ.get("EXPERIMENT_A2A_TIMEOUT", 20)) if real else A2A_TIMEOUT_SECONDS
    )
    if real:
        # a real model needs seconds per call: lengthen the A2A timeout and the injected delay
        a2a_timeout = float(os.environ.get("EXPERIMENT_A2A_TIMEOUT", 20))
        scenario = replace(
            scenario,
            faults=tuple(
                replace(f, seconds=a2a_timeout + 5) if f.kind == "delay" else f
                for f in scenario.faults
            ),
        )
    ask_timeout = float(
        os.environ.get(
            "EXPERIMENT_ASK_TIMEOUT",
            REAL_MODEL_ASK_TIMEOUT_SECONDS if real else ASK_TIMEOUT_SECONDS,
        )
    )
    max_llm = int(os.environ.get("EXPERIMENT_MAX_LLM_CALLS", 20)) if real else None
    if real:
        print(
            f"実モデルで実行します（LLM 呼び出し上限：{max_llm}/質問、待ち時間：{ask_timeout}秒）"
        )
    with LocalSystem(
        model_backend=args.model,
        max_llm_calls=max_llm,
        auth=scenario.revokes_token,
        a2a_timeout=a2a_timeout,
    ) as system:
        result = asyncio.run(
            run_scenario(
                system,
                scenario,
                ask_timeout=ask_timeout,
                use_cases=REAL_USE_CASES_ALL if real else USE_CASES_ALL,
            )
        )
    saved = save(result, results_dir, prefix=prefix)
    print(f"保存：{saved}（復旧：{'はい' if result.recovered else 'いいえ'}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
