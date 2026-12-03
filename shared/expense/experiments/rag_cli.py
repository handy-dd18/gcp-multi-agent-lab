"""`python -m experiments.rag_cli run <scenario>` and `... report` (T-42, T-44)."""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from .rag_cases import RAG_SCENARIOS
from .rag_change import CHANGE_SCENARIOS, build_change_report, run_change_scenario
from .rag_change import save as save_change
from .rag_runner import build_rag_report, run_rag_scenario, save
from .runner import max_calls

DEFAULT_ARTICLE = Path(__file__).resolve().parents[3] / "articles" / "05-rag"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rag_experiments")
    parser.add_argument("--article", type=Path, default=DEFAULT_ARTICLE)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("scenario", choices=sorted([*RAG_SCENARIOS, *CHANGE_SCENARIOS]))
    sub.add_parser("report")
    args = parser.parse_args(argv)
    results_dir = args.article / "results"
    if args.command == "report":
        print(
            build_rag_report(results_dir, args.article / "predictions", list(RAG_SCENARIOS)), end=""
        )
        print()
        print(build_change_report(results_dir, args.article / "predictions"), end="")
        return 0
    prediction = args.article / "predictions" / f"{args.scenario}.yaml"
    if not prediction.exists():
        print(f"予測がありません。先に {prediction} を書いて、コミットしてください。")
        return 2
    print(f"呼び出し回数の上限：{max_calls()}（環境変数 EXPERIMENT_MAX_CALLS）")
    if args.scenario in CHANGE_SCENARIOS:
        change = asyncio.run(run_change_scenario(CHANGE_SCENARIOS[args.scenario]))
        print(f"保存：{save_change(change, results_dir)}")
        return 0
    result = asyncio.run(run_rag_scenario(RAG_SCENARIOS[args.scenario]))
    print(f"保存：{save(result, results_dir)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
