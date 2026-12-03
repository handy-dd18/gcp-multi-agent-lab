"""T-20: compare Memory Bank similarity search by embedding model.

Create the two banks with `terraform apply` in infra/, then run from agents/sample_agent:
    uv run python ../../articles/01-base-and-state/embedding_compare.py
The same facts are written with memories.create, so memory generation is not involved.
Run it once per apply: a second run would add the facts again.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ARTICLE = Path(__file__).resolve().parent
sys.path.insert(0, str(Path.cwd()))

import agentplatform  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

FACTS = {
    "receipt": "大阪出張のとき、宿泊先の領収書は会社名の宛名でもらうようにしている",
    "lunch": "昼食は辛いものが苦手なので、いつもうどんを選んでいる",
    "meeting": "定例会議は毎週火曜の午後に、小さい会議室を予約している",
    "commute": "通勤には自転車を使っていて、雨の日だけバスに乗る",
}
# query -> the fact that should come first (None: no related fact)
QUERIES = {
    "レシートの名義はどうしていたか": "receipt",
    "通勤の方法": "commute",
    "昼食の好み": "lunch",
    "会議室の予約": "meeting",
    "量子力学": None,
}
SCOPE = {"user_id": "u-embedding"}


def main() -> None:
    load_dotenv(Path.cwd() / ".env")
    banks = json.loads(
        subprocess.check_output(
            ["terraform", f"-chdir={ARTICLE / 'infra'}", "output", "-json", "memory_banks"]
        )
    )
    client = agentplatform.Client(
        project=os.environ["GOOGLE_CLOUD_PROJECT"],
        location=os.environ.get("AGENT_RUNTIME_LOCATION", "us-central1"),
    )
    result = {"started_at": datetime.now(UTC).isoformat(), "models": {}}
    keys = {text: key for key, text in FACTS.items()}
    for model, name in banks.items():
        for fact in FACTS.values():
            client.memory_banks.memories.create(name=name, fact=fact, scope=SCOPE)
        searches = {}
        for query, expected in QUERIES.items():
            found = client.memory_banks.memories.retrieve(
                name=name,
                scope=SCOPE,
                similarity_search_params={"search_query": query, "top_k": 10},
            )
            ranked = [{"fact": keys[r.memory.fact], "distance": r.distance} for r in found]
            searches[query] = {"expected": expected, "ranked": ranked}
        result["models"][model] = searches

    out = ARTICLE / "results"
    out.mkdir(exist_ok=True)
    path = out / f"embedding-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    for model, searches in result["models"].items():
        print(f"## {model}")
        for query, s in searches.items():
            ranked = ", ".join(f"{r['fact']}={r['distance']:.4f}" for r in s["ranked"])
            print(f"{query} (expected {s['expected']}): {ranked}")


if __name__ == "__main__":
    main()
