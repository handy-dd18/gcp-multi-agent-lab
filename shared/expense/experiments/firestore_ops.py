"""T-18: the restart (T-12) and memory (T-13) checks against the Firestore emulator.

FIRESTORE_EMULATOR_HOST=localhost:8686 uv run python -m experiments.firestore_ops run|report
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import yaml

from . import memory_ops, restart


def run(article: Path) -> Path:
    if not os.environ.get("FIRESTORE_EMULATOR_HOST"):
        raise SystemExit("FIRESTORE_EMULATOR_HOST is required; this never talks to real Firestore")
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    # A new emulator project per run, so data left by earlier runs cannot be found.
    os.environ["GOOGLE_CLOUD_PROJECT"] = f"demo-lab-{stamp.lower()}"
    os.environ["SESSION_BACKEND"] = os.environ["MEMORY_BACKEND"] = "firestore"
    restart.CONFIGS["firestore"] = {"SESSION_BACKEND": "firestore", "TASK_STORE": "memory"}

    sessions = restart.measure("firestore")  # there is no Firestore task store (ADR-0009)
    before = sessions["before"]["events"]
    follow = sessions["follow_up"]
    judged = {
        "F-1": "kept" if sessions["after_restart"]["events"] >= before > 0 else "lost",
        "F-2": "error"
        if follow["error"]
        else "history_continues"
        if follow["events"] > before
        else "no_error_history_empty",
    }
    memory = asyncio.run(memory_ops.measure_all())
    result = {
        "started_at": datetime.now(UTC).isoformat(),
        "judged": {**judged, **memory["observed"]},
        "restart": sessions,
        "controls": memory["controls"],
    }
    out = article / "results"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"firestore-{stamp}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def report(article: Path) -> str:
    files = sorted((article / "results").glob("firestore-*.json"))
    if not files:
        return "（結果がありません）\n"
    result = json.loads(files[-1].read_text(encoding="utf-8"))
    prediction = yaml.safe_load((article / "predictions" / "firestore.yaml").read_text("utf-8"))
    lines = ["| 項目 | 内容 | 予測 | 実測 | 一致 |", "| --- | --- | --- | --- | --- |"]
    for item, spec in prediction["items"].items():
        actual = result["judged"].get(item, "（未測定）")
        match = "○" if actual == spec["prediction"] else "×"
        lines.append(f"| {item} | {spec['question']} | {spec['prediction']} | {actual} | {match} |")
    lines += ["", "後付けの対照（予測なし）", "", "| 条件 | M-1 | M-2 | M-3 | M-4 | M-5 |"]
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for name, values in result["controls"].items():
        lines.append(f"| {name} | " + " | ".join(values[k] for k in sorted(values)) + " |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    article = Path(__file__).resolve().parents[3] / "articles" / "01-base-and-state"
    if sys.argv[1:] == ["run"]:
        print(run(article))
    elif sys.argv[1:] == ["report"]:
        print(report(article), end="")
    else:
        raise SystemExit("usage: python -m experiments.firestore_ops run|report")
