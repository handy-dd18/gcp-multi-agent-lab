"""Does an A2A timeout longer than the SSE keep-alive (15 s) fire on Agent Runtime?

The status_agent runtime is deployed with a 25 s delay on each model call. `stream` records when
each line of one streaming response arrives; `timeouts` calls it through RemoteA2aAgent with the
A2A timeout at 10 and 20 seconds.

    uv run python -m experiments.runtime_timeout run
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from datetime import UTC, datetime

import httpx

from expense.common.a2a_support import GoogleBearerAuth

from .runtime_measure import endpoints, save
from .system import LocalSystem
from .usecases import USE_CASES_BY_ID

GAP_SECONDS = 20  # the A2A stream quota (10/min) is shared with other work in the project


def stream(url: str) -> dict:
    body = {
        "message": {
            "messageId": f"m-{time.time_ns()}",
            "role": "ROLE_USER",
            "parts": [{"text": "APP-0001 の状況は？"}],
        },
        "metadata": {"user_id": "user-a"},
    }
    lines = []
    started = time.monotonic()
    with httpx.stream(
        "POST",
        url + "/message:stream",
        json=body,
        headers={"A2A-Version": "1.0"},
        auth=GoogleBearerAuth(),
        timeout=180,
    ) as reply:
        for line in reply.iter_lines():
            if line:
                lines.append([round(time.monotonic() - started, 1), line[:60]])
        status = reply.status_code
    return {"http": status, "seconds": round(time.monotonic() - started, 1), "lines": lines}


async def timeout_call(url: str, limit: float) -> dict:
    os.environ["A2A_AUTH"] = "google"
    with LocalSystem("remote", a2a_timeout=limit) as system:
        system._url = lambda name: url  # the specialist is the runtime, not a local process
        started = time.monotonic()
        text = await asyncio.wait_for(system.ask(USE_CASES_BY_ID["UC-2"]), 150)
    return {
        "a2a_timeout": limit,
        "seconds": round(time.monotonic() - started, 1),
        "answered": "承認待ち" in text,
        "text": text[:300],
    }


def run() -> None:
    url = endpoints()["status_agent"]
    result = {"started_at": datetime.now(UTC).isoformat(), "stream": stream(url), "timeouts": []}
    print(json.dumps(result["stream"], ensure_ascii=False, indent=1), flush=True)
    for limit in (10.0, 20.0):
        time.sleep(GAP_SECONDS + 50)  # let an abandoned request finish
        result["timeouts"].append(asyncio.run(timeout_call(url, limit)))
        print(result["timeouts"][-1], flush=True)
    save("runtime-timeout", result)


if __name__ == "__main__":
    if sys.argv[1:] != ["run"]:
        raise SystemExit("usage: python -m experiments.runtime_timeout run")
    run()
