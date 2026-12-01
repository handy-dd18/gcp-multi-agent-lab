"""T-13: four operations on the memory service (restart, other agent, other user, paraphrase)."""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import yaml
from google.adk.events.event import Event
from google.adk.memory import BaseMemoryService
from google.adk.sessions import InMemorySessionService
from google.genai import types

from expense.common.state import build_memory_service

APP, OTHER_APP = "orchestrator", "status_agent"
USER, OTHER_USER = "user-a", "user-b"
STORED = "大阪出張のとき、宿泊先の領収書は会社名の宛名でもらうようにしている"
SAME_WORDS = "領収書の宛名"
PARAPHRASE = "レシートの名義はどうしていたか"


# Post-hoc controls (not predicted). They explain M-1 and show that M-3 to M-5 are not
# "not_found" merely because nothing is ever found in Japanese.
EN_STORED = "When I travel to Osaka I ask the hotel for a receipt addressed to my company"
EN_SAME_WORDS = "receipt addressed"
EN_PARAPHRASE = "invoice name"
JA_EXACT_RUN = "宿泊先の領収書は会社名の宛名でもらうようにしている"  # one punctuation-delimited run


async def _remember(service: BaseMemoryService, stored: str = STORED) -> None:
    sessions = InMemorySessionService()
    session = await sessions.create_session(app_name=APP, user_id=USER)
    event = Event(
        author="user", content=types.Content(role="user", parts=[types.Part(text=stored)])
    )
    await sessions.append_event(session, event)
    session = await sessions.get_session(app_name=APP, user_id=USER, session_id=session.id)
    await service.add_session_to_memory(session)


async def _found(service: BaseMemoryService, app: str, user: str, query: str) -> str:
    response = await service.search_memory(app_name=app, user_id=user, query=query)
    return "found" if response.memories else "not_found"


async def measure(
    stored: str = STORED, same_words: str = SAME_WORDS, paraphrase: str = PARAPHRASE
) -> dict[str, str]:
    service = build_memory_service()
    await _remember(service, stored)
    observed = {
        "M-1": await _found(service, APP, USER, same_words),
        "M-2": await _found(service, APP, USER, paraphrase),
        "M-3": await _found(service, APP, OTHER_USER, same_words),
        "M-4": await _found(service, OTHER_APP, USER, same_words),
    }
    observed["M-5"] = await _found(build_memory_service(), APP, USER, same_words)  # a restart
    return observed


async def measure_all() -> dict:
    return {
        "observed": await measure(),
        "controls": {
            "en": await measure(EN_STORED, EN_SAME_WORDS, EN_PARAPHRASE),
            "ja_exact_run": await measure(STORED, JA_EXACT_RUN, PARAPHRASE),
        },
    }


def run(article: Path) -> Path:
    result = {"started_at": datetime.now(UTC).isoformat(), **asyncio.run(measure_all())}
    out = article / "results"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"memory_ops-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def report(article: Path) -> str:
    files = sorted((article / "results").glob("memory_ops-*.json"))
    if not files:
        return "（結果がありません）\n"
    observed = json.loads(files[-1].read_text(encoding="utf-8"))["observed"]
    prediction = yaml.safe_load((article / "predictions" / "memory_ops.yaml").read_text("utf-8"))
    lines = ["| 項目 | 内容 | 予測 | 実測 | 一致 |", "| --- | --- | --- | --- | --- |"]
    for item, spec in prediction["items"].items():
        actual = observed.get(item, "（未測定）")
        match = "○" if actual == spec["prediction"] else "×"
        lines.append(f"| {item} | {spec['question']} | {spec['prediction']} | {actual} | {match} |")
    controls = json.loads(files[-1].read_text(encoding="utf-8")).get("controls", {})
    if controls:
        lines += ["", "後付けの対照（予測なし）", "", "| 条件 | M-1 | M-2 | M-3 | M-4 | M-5 |"]
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for name, values in controls.items():
            lines.append(f"| {name} | " + " | ".join(values[k] for k in sorted(values)) + " |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    article = Path(__file__).resolve().parents[3] / "articles" / "01-base-and-state"
    if sys.argv[1:] == ["run"]:
        print(run(article))
    elif sys.argv[1:] == ["report"]:
        print(report(article), end="")
    else:
        raise SystemExit("usage: python -m experiments.memory_ops run|report")
