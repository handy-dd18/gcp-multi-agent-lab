"""`python -m expense.rag.cli plan|apply --source DIR --index FILE` (REQ-RAG-06)."""

from __future__ import annotations

import argparse
from pathlib import Path

from .documents import DEFAULT_DOCS_DIR
from .ingest import IndexState, apply, format_plan, plan


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rag")
    parser.add_argument("command", choices=("plan", "apply"))
    parser.add_argument("--source", type=Path, default=DEFAULT_DOCS_DIR)
    parser.add_argument("--index", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "plan":
        print(format_plan(plan(args.source, IndexState.load(args.index))))
    else:
        applied = apply(args.source, args.index)
        print(f"反映した差分：{len(applied)} 件")
        for change in applied:
            print(f"  {change.kind} {change.path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
