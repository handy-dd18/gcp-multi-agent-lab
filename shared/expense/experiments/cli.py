"""`python -m experiments.cli run <scenario>` and `... report` (T-11)."""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from .report import build_report
from .runner import max_calls, run_scenario, save
from .scenarios import SCENARIOS
from .system import LocalSystem

DEFAULT_ARTICLE = Path(__file__).resolve().parents[3] / "articles" / "03-fault-injection"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="experiments")
    parser.add_argument("--article", type=Path, default=DEFAULT_ARTICLE)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="inject a failure, ask, recover, and save the result")
    run.add_argument("scenario", choices=sorted(SCENARIOS))
    sub.add_parser("report", help="print the prediction vs measurement table (Markdown)")
    args = parser.parse_args(argv)

    results_dir = args.article / "results"
    if args.command == "report":
        print(build_report(results_dir, args.article / "predictions"), end="")
        return 0

    scenario = SCENARIOS[args.scenario]
    if not scenario.local:
        print(f"{scenario.name} は、ローカルでは実行できません（{scenario.description}）。")
        return 2
    prediction = args.article / "predictions" / f"{scenario.name}.yaml"
    if not prediction.exists():
        print(f"予測がありません。先に {prediction} を書いて、コミットしてください。")
        return 2
    print(f"呼び出し回数の上限：{max_calls()}（環境変数 EXPERIMENT_MAX_CALLS）")
    with LocalSystem() as system:
        result = asyncio.run(run_scenario(system, scenario))
    print(f"保存：{save(result, results_dir)}（復旧：{'はい' if result.recovered else 'いいえ'}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
