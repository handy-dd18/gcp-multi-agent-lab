"""T-23 (local): does one inquiry become one trace across three A2A processes?

    uv run python -m experiments.trace_local --out DIR [--propagation]

Starts orchestrator, policy_agent and status_agent as processes (stub model), sends UC-3,
and groups the spans each process wrote by trace_id.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

from expense.common.a2a_support import remote_specialist
from tests.test_a2a_processes import ROOT, free_port, start, wait_ready
from tests.test_specialists import ask

QUESTION = "交通費の規程と、私の申請の状況を教えて"  # UC-3


def load_spans(directory: Path) -> list[dict]:
    return [
        json.loads(line)
        for f in sorted(directory.glob("*.jsonl"))
        for line in f.read_text(encoding="utf-8").splitlines()
    ]


def summarize(spans: list[dict]) -> dict:
    """Per trace: which services took part, and whether every span's parent is in the trace."""
    traces: dict[str, list[dict]] = defaultdict(list)
    for s in spans:
        traces[s["trace_id"]].append(s)
    result = []
    for tid, items in traces.items():
        ids = {s["span_id"] for s in items}
        result.append(
            {
                "trace": tid[:8],
                "services": sorted({s["service"] for s in items}),
                "spans": len(items),
                "roots": sum(1 for s in items if s["parent_id"] is None),
                "orphans": sum(1 for s in items if s["parent_id"] and s["parent_id"] not in ids),
            }
        )
    return {
        "trace_count": len(traces),
        "traces": sorted(result, key=lambda t: -t["spans"]),
        "span_names": sorted({s["name"] for s in spans}),
    }


async def run(out: Path, propagation: bool) -> dict:
    if out.exists():
        shutil.rmtree(out)
    trace_env = {"TRACE_DIR": str(out), "TRACE_PROPAGATION": str(propagation).lower()}
    ports = {r: free_port() for r in ("policy_agent", "status_agent", "orchestrator")}
    urls = {r: f"http://127.0.0.1:{p}" for r, p in ports.items()}
    base = {**trace_env, "TRUST_CALLER_USER_ID": "true"}
    procs: list[subprocess.Popen] = []
    try:
        for r in ("policy_agent", "status_agent"):
            procs.append(start(r, ports[r], base))
            wait_ready(urls[r], procs[-1])
        orch_env = {
            **base,
            "ORCHESTRATION_MODE": "remote",
            "POLICY_AGENT_URL": urls["policy_agent"],
            "STATUS_AGENT_URL": urls["status_agent"],
        }
        procs.append(start("orchestrator", ports["orchestrator"], orch_env))
        wait_ready(urls["orchestrator"], procs[-1])
        client = remote_specialist("orchestrator", urls["orchestrator"])
        answer = await ask(client, QUESTION)
    finally:
        for p in procs:
            p.terminate()
            p.wait(timeout=10)
    summary = summarize(load_spans(out))
    summary["propagation"] = propagation
    summary["answer_has_both"] = "POL-001" in answer and "APP-0001" in answer
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--propagation", action="store_true")
    args = ap.parse_args()
    os.chdir(ROOT)
    print(json.dumps(asyncio.run(run(args.out, args.propagation)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.exit(main())
