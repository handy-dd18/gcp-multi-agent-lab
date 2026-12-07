"""T-22f: send UC-1..3 to the article 4 orchestrator and keep the answer text.

    uv run python -m experiments.a04_llm LABEL REPEAT

The runtimes must be deployed with MODEL_BACKEND=gemini. Results go to the article 4
results/ folder (not tracked).
"""

from __future__ import annotations

import json
import sys
import time

from experiments import a04_runtime as a


def answer_text(reply_text: str) -> str:
    task = json.loads(reply_text).get("task") or {}
    return "".join(p.get("text", "") for x in task.get("artifacts", []) for p in x.get("parts", []))


def main() -> None:
    label, repeat = sys.argv[1], int(sys.argv[2])
    s = a.session()
    url = a.endpoints(s)["orchestrator"]
    a.RESULTS.mkdir(parents=True, exist_ok=True)
    for i in range(repeat):
        for uc, question, _ in a.USE_CASES:
            r = a.send(s, url, question)
            row = {
                "label": label,
                "at_jst": a.jst(),
                "uc": uc,
                "i": i,
                "http": r.get("http"),
                "state": r.get("state"),
                "answer": answer_text(r["text"]) if r.get("http") == 200 else "",
            }
            with (a.RESULTS / f"a04_llm_{label}.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(json.dumps(row, ensure_ascii=False), flush=True)
            time.sleep(15)


if __name__ == "__main__":
    main()
