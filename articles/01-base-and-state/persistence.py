"""T-21: does memory (and Firestore session history) survive a real process restart?

Run from shared/expense:
    uv run python ../../articles/01-base-and-state/persistence.py memory
    FIRESTORE_EMULATOR_HOST=localhost:8686 uv run python <this> firestore-emulator
    GOOGLE_CLOUD_PROJECT=<PROJECT_ID> uv run python <this> firestore-real   # infra-firestore/
Memories are written by one process and searched by another one started afterwards.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from expense.common.state import build_memory_service  # noqa: E402
from experiments import memory_ops, restart  # noqa: E402

RESULTS = Path(__file__).resolve().parent / "results"
CASES = {
    "en": (memory_ops.EN_STORED, memory_ops.EN_SAME_WORDS),
    "ja": (memory_ops.STORED, memory_ops.SAME_WORDS),
}


async def write(user: str, case: str) -> dict:
    memory_ops.USER = user
    await memory_ops._remember(build_memory_service(), CASES[case][0])
    return {"written": True}


async def search(user: str, case: str) -> dict:
    service = build_memory_service()
    response = await service.search_memory(
        app_name=memory_ops.APP, user_id=user, query=CASES[case][1]
    )
    result = {"found": len(response.memories)}
    if os.environ["MEMORY_BACKEND"] == "firestore":
        # Count the documents themselves, to tell "not stored" from "not matched".
        from google.cloud.firestore_v1.base_query import FieldFilter

        query = service.client.collection(service.memories_collection).where(
            filter=FieldFilter("userId", "==", user)
        )
        result["documents"] = len([d async for d in query.stream()])
    return result


def child(*args: str) -> dict:
    """Run one operation in a new Python process, which exits before the next one starts."""
    done = subprocess.run(
        [sys.executable, __file__, "child", *args], capture_output=True, text=True, timeout=120
    )
    if done.returncode:
        return {"error": done.stderr.strip().splitlines()[-1][:600]}
    return json.loads(done.stdout.strip().splitlines()[-1])


def main(target: str) -> None:
    emulator = os.environ.get("FIRESTORE_EMULATOR_HOST")
    if target == "firestore-emulator" and not emulator:
        raise SystemExit("FIRESTORE_EMULATOR_HOST is required")
    if target == "firestore-real" and (emulator or not os.environ.get("GOOGLE_CLOUD_PROJECT")):
        raise SystemExit("unset FIRESTORE_EMULATOR_HOST and set GOOGLE_CLOUD_PROJECT")
    backend = "memory" if target == "memory" else "firestore"
    os.environ["MEMORY_BACKEND"] = backend
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    result: dict = {"target": target, "started_at": datetime.now(UTC).isoformat(), "memory": {}}
    for case in CASES:
        user = f"u-{stamp}-{case}"
        result["memory"][case] = {
            "write": child("write", user, case),
            "search_after_restart": child("search", user, case),
        }
    if backend == "firestore":
        restart.CONFIGS["firestore"] = {"SESSION_BACKEND": "firestore", "TASK_STORE": "memory"}
        restart.CONTEXT = f"ctx-restart-{stamp}"
        restart.USER = f"A2A_USER_{restart.CONTEXT}"
        result["sessions"] = restart.measure("firestore")
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"persistence-{target}-{stamp}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    if sys.argv[1] == "child":
        operation, user, case = sys.argv[2:]
        print(json.dumps(asyncio.run({"write": write, "search": search}[operation](user, case))))
    elif sys.argv[1] in ("memory", "firestore-emulator", "firestore-real"):
        main(sys.argv[1])
    else:
        raise SystemExit("usage: persistence.py memory|firestore-emulator|firestore-real")
