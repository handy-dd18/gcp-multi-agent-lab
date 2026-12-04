"""T-20: measure managed Sessions and Memory Bank on the deployed sample_agent.

Run from agents/sample_agent:
    uv run python ../../articles/01-base-and-state/cloud_state.py <step>
steps: seed -> memory -> search -> memories-before -> after-restart (C-1..C-3)
       -> memories-after-restart (P-7, P-9) -> after-redeploy (C-4) -> memories-after-redeploy (P-8)
Results are written to articles/01-base-and-state/results/ (not committed).
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from dotenv import load_dotenv  # noqa: E402

from deploy.cli import _client, _find_existing  # noqa: E402
from deploy.settings import DeploySettings  # noqa: E402

RESULTS = Path(__file__).resolve().parent / "results"
STATE = RESULTS / "cloud_state.json"

USER, OTHER_USER, MEMORY_USER = "u-state", "u-other", "u-memory"
PASSPHRASE = "青いクジラ"
RECEIPT = "大阪出張のとき、宿泊先の領収書は会社名の宛名でもらうようにしている"
DISTRACTORS = (
    "昼食は辛いものが苦手なので、いつもうどんを選んでいる",
    "定例会議は毎週火曜の午後に、小さい会議室を予約している",
    "通勤には自転車を使っていて、雨の日だけバスに乗る",
)
PARAPHRASE = "レシートの名義はどうしていたか"
CONTROL = "領収書の宛名"  # shares words with RECEIPT; not part of the predictions


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def runtime():
    load_dotenv(Path.cwd() / ".env")
    settings = DeploySettings.from_env()
    client = _client(settings)
    name = _find_existing(client, settings).api_resource.name
    return client, name, client.runtimes.get(name=name)


def ask(agent, user_id: str, session_id: str, message: str) -> str:
    texts = []
    for event in agent.stream_query(user_id=user_id, session_id=session_id, message=message):
        event = event.get("output", event)
        if "error" in event or "code" in event:
            raise RuntimeError(event)
        for part in (event.get("content") or {}).get("parts", []):
            texts.append(part.get("text") or "")
    return "".join(texts)


def read_session(agent, user_id: str, session_id: str) -> dict:
    try:
        session = agent.get_session(user_id=user_id, session_id=session_id)
    except Exception as e:  # The error itself is the observation for C-3.
        return {"error": f"{type(e).__name__}: {e}"[:600]}
    events = (session or {}).get("events", [])
    return {"events": len(events), "session_returned": bool(session)}


def seed(agent, record: dict) -> None:
    session = agent.create_session(user_id=USER)
    record["session_id"] = session["id"]
    record["first_answer"] = ask(
        agent, USER, session["id"], f"合言葉は「{PASSPHRASE}」です。この会話の中で覚えておいて。"
    )
    record["before"] = read_session(agent, USER, session["id"])
    record["seeded_at"] = now()


def memory(client, name: str, agent, record: dict) -> None:
    import asyncio

    for text in (RECEIPT, *DISTRACTORS):
        session = agent.create_session(user_id=MEMORY_USER)
        ask(agent, MEMORY_USER, session["id"], text)
        full = agent.get_session(user_id=MEMORY_USER, session_id=session["id"])
        asyncio.run(agent.async_add_session_to_memory(session=full))
        record.setdefault("memory_sources", []).append({"text": text, "added_at": now()})


def search(client, name: str, agent, record: dict) -> None:
    import asyncio

    scope = {"app_name": name.split("/")[-1], "user_id": MEMORY_USER}
    for label, query in (("paraphrase", PARAPHRASE), ("control", CONTROL)):
        response = asyncio.run(agent.async_search_memory(user_id=MEMORY_USER, query=query))
        # The ADK response drops distances, so read them from the Memory Bank API as well.
        raw = client.memory_banks.memories.retrieve(
            name=name, scope=scope, similarity_search_params={"search_query": query, "top_k": 10}
        )
        record[f"search_{label}"] = {
            "query": query,
            "at": now(),
            "adk": [
                "".join(p.get("text") or "" for p in m["content"]["parts"])
                for m in response.get("memories", [])
            ],
            "api": [{"fact": r.memory.fact, "distance": r.distance} for r in raw],
        }


def memories(client, name: str, agent, record: dict, label: str) -> None:
    """List the stored memories, then ask about one of them in a new session (T-21)."""
    scope = {"app_name": name.split("/")[-1], "user_id": MEMORY_USER}
    listed = client.memory_banks.memories.retrieve(name=name, scope=scope)
    entry = {"at": now(), "facts": sorted(r.memory.fact for r in listed)}
    session = agent.create_session(user_id=MEMORY_USER)
    entry["question"] = PARAPHRASE
    entry["answer"] = ask(agent, MEMORY_USER, session["id"], PARAPHRASE)
    record[f"memories_{label}"] = entry


def after_restart(agent, record: dict) -> None:
    sid = record["session_id"]
    record["after_restart"] = {"at": now(), **read_session(agent, USER, sid)}
    record["after_restart"]["answer"] = ask(
        agent, USER, sid, "さっき伝えた合言葉を、そのまま答えて。"
    )
    record["after_restart"]["after_answer"] = read_session(agent, USER, sid)
    record["other_user"] = read_session(agent, OTHER_USER, sid)


def after_redeploy(agent, record: dict) -> None:
    record["after_redeploy"] = {"at": now(), **read_session(agent, USER, record["session_id"])}


def main(step: str) -> None:
    RESULTS.mkdir(exist_ok=True)
    record = json.loads(STATE.read_text()) if STATE.exists() else {}
    client, name, agent = runtime()
    try:
        if step == "seed":
            seed(agent, record)
        elif step == "memory":
            memory(client, name, agent, record)
        elif step == "search":
            search(client, name, agent, record)
        elif step == "after-restart":
            after_restart(agent, record)
        elif step == "after-redeploy":
            after_redeploy(agent, record)
        elif step.startswith("memories-"):
            label = step.removeprefix("memories-").replace("-", "_")
            memories(client, name, agent, record, label)
        else:
            raise SystemExit(f"unknown step: {step}")
    finally:
        STATE.write_text(json.dumps(record, ensure_ascii=False, indent=2, default=str))
    print(json.dumps(record, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main(sys.argv[1])
