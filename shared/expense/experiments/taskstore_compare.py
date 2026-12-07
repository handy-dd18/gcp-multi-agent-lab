"""T-24L: the in-memory A2A task store against a database one (PostgreSQL in local Docker).

    docker run -d --name lab-a02-postgres -e POSTGRES_PASSWORD=local -p 127.0.0.1:55432:5432 \
        postgres:16-alpine
    uv run --with asyncpg python -m experiments.taskstore_compare run
    docker rm -f -v lab-a02-postgres

Two status_agent A2A servers (A, B). Per store: time SendMessage on A, read a finished task from
B, restart A and read it again. For PostgreSQL, also resubscribe from B to a task A is running.
"""

from __future__ import annotations

import asyncio
import json
import statistics
import sys
import tempfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
import yaml

from expense.common import faults

from .resubscribe import HEADERS, Server, _body, _state, get_task, stream_events
from .system import _free_port

DB_URL = "postgresql+asyncpg://postgres:local@127.0.0.1:55432/postgres"
DSN = "postgresql://postgres:local@127.0.0.1:55432/postgres"
ROUNDS = 3  # memory and postgres alternate, so a slow moment of the PC hits both
CALLS = 30  # timed calls per store and round
WARMUP = 3
QUESTION = "APP-0001 の状況は？"


def _message(n: str) -> dict:
    return {"messageId": f"m-{n}", "role": "ROLE_USER", "parts": [{"text": QUESTION}]}


def _send(client: httpx.Client, base: str, n: str) -> tuple[float, dict]:
    started = time.perf_counter()
    reply = client.post(base + "/", json=_body("SendMessage", {"message": _message(n)}))
    seconds = time.perf_counter() - started
    return seconds, reply.json()["result"]["task"]


def _read(base: str, task_id: str) -> str:
    result = get_task(base, task_id)
    if "error" in result:
        return "not_found" if "not found" in str(result["error"]).lower() else str(result["error"])
    return "found_" + str(_state(result)).removeprefix("TASK_STATE_").lower()


def one_store(store: str, tmp: Path, label: str) -> dict:
    env = {"TASK_STORE": store, "SESSION_BACKEND": "memory", "FAULT_FILE": str(tmp / "f.json")}
    if store == "sql":
        env["TASK_DB_URL"] = DB_URL
    a, b = Server(env, _free_port()), Server(env, _free_port())
    try:
        a.start()
        b.start()
        with httpx.Client(headers=HEADERS, timeout=30) as client:
            for i in range(WARMUP):
                _send(client, a.base, f"{label}-w{i}")
            timed = [_send(client, a.base, f"{label}-{i}") for i in range(CALLS)]
        task = timed[-1][1]
        out = {
            "seconds": [round(s, 4) for s, _ in timed],
            "states": sorted({_state(t) for _, t in timed}),
            "read_on_a": _read(a.base, task["id"]),
            "read_on_b": _read(b.base, task["id"]),
        }
        a.stop()
        a.start()
        out["read_on_a_after_restart"] = _read(a.base, task["id"])
        return out
    finally:
        a.stop()
        b.stop()


async def _sql(query: str) -> list:
    import asyncpg

    conn = await asyncpg.connect(DSN)
    try:
        return await conn.fetch(query)
    finally:
        await conn.close()


def resubscribe_postgres(tmp: Path) -> dict:
    fault_file = tmp / "resub-faults.json"
    env = {"TASK_STORE": "sql", "TASK_DB_URL": DB_URL, "SESSION_BACKEND": "memory"}
    env["FAULT_FILE"] = str(fault_file)
    a, b = Server(env, _free_port()), Server(env, _free_port())
    try:
        a.start()
        b.start()
        faults.activate(fault_file, [faults.Fault(point="model", kind="delay", seconds=4.0)])
        message = _message("resub") | {"contextId": "ctx-resub-pg"}
        origin: list = []
        sender = threading.Thread(
            target=stream_events,
            args=(a.base, "SendStreamingMessage", {"message": message}, 60, origin),
            daemon=True,
        )
        sender.start()
        rows: list = []
        deadline = time.monotonic() + 15
        while not rows and time.monotonic() < deadline:
            time.sleep(0.2)
            rows = asyncio.run(_sql("SELECT id FROM tasks WHERE context_id = 'ctx-resub-pg'"))
        task_id = rows[0]["id"]
        before = _read(b.base, task_id)
        on_a: list = []
        on_b: list = []
        watchers = [
            threading.Thread(
                target=stream_events,
                args=(s.base, "SubscribeToTask", {"id": task_id}, 25, sink),
                daemon=True,
            )
            for s, sink in ((a, on_a), (b, on_b))
        ]
        for w in watchers:
            w.start()
        end = time.monotonic() + 60
        for t in (sender, *watchers):
            t.join(max(0.0, end - time.monotonic()))
        return {
            "read_on_b_while_running": before,
            "origin_on_a": origin,
            "subscribe_on_a": on_a,
            "subscribe_on_b": on_b,
            "read_on_b_after": _read(b.base, task_id),
        }
    finally:
        a.stop()
        b.stop()


def measure() -> dict:
    asyncio.run(_sql("DROP TABLE IF EXISTS tasks"))
    with tempfile.TemporaryDirectory() as tmp:
        rounds = [
            {store: one_store(store, Path(tmp), f"{store}-{i}") for store in ("memory", "sql")}
            for i in range(ROUNDS)
        ]
        resub = resubscribe_postgres(Path(tmp))
    version = asyncio.run(_sql("SHOW server_version"))[0][0]
    return {"postgres": version, "rounds": rounds, "resubscribe": resub}


def judge(data: dict) -> dict[str, str]:
    def every(store: str, key: str) -> str:
        return "/".join(sorted({r[store][key] for r in data["rounds"]}))

    def median(store: str) -> float:
        return statistics.median(s for r in data["rounds"] for s in r[store]["seconds"])

    diff = median("sql") - median("memory")
    kinds = [k for _, k in data["resubscribe"]["subscribe_on_b"] if not k.startswith("http:")]
    return {
        "P-1": every("memory", "read_on_a_after_restart"),
        "P-2": every("sql", "read_on_a_after_restart"),
        "P-3": every("memory", "read_on_b"),
        "P-4": every("sql", "read_on_b"),
        "P-5": "0.05 秒未満" if diff < 0.05 else f"{diff:.3f} 秒",
        "P-6": "terminal_event_received"
        if any("COMPLETED" in k for k in kinds[1:])
        else "no_terminal_event",
    }


def run(article: Path) -> Path:
    data = measure()
    result = {"started_at": datetime.now(UTC).isoformat(), "observed": data, "judged": judge(data)}
    out = article / "results"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"taskstore-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    for store in ("memory", "sql"):
        per = [statistics.median(r[store]["seconds"]) for r in data["rounds"]]
        every = [s for r in data["rounds"] for s in r[store]["seconds"]]
        print(store, "median", statistics.median(every), "per round", per, "max", max(every))
        print(
            store, [{k: v for k, v in r[store].items() if k != "seconds"} for r in data["rounds"]]
        )
    print(json.dumps(data["resubscribe"], ensure_ascii=False))
    prediction = yaml.safe_load((article / "predictions" / "taskstore_compare.yaml").read_text())
    for item, spec in prediction["items"].items():
        print(item, spec["prediction"], "->", result["judged"][item])
    return path


if __name__ == "__main__":
    if sys.argv[1:] != ["run"]:
        raise SystemExit("usage: python -m experiments.taskstore_compare run")
    run(Path(__file__).resolve().parents[3] / "articles" / "02-split-unit")
