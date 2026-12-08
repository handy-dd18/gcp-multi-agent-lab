"""Does ADK's `timeout` on an agent stop an in-process specialist call made through AgentTool?

    uv run python -m experiments.node_timeout

Stub model, no cloud. The status specialist's two model calls are each delayed by 6 seconds.
"""

import asyncio
import os
import tempfile
import time
from pathlib import Path

from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from expense import orchestrator, policy_agent, status_agent
from expense.common import faults


async def run(timeout: float | None) -> None:
    specialists = [policy_agent.build_agent(), status_agent.build_agent()]
    specialists[1].timeout = timeout
    sessions = InMemorySessionService()
    runner = Runner(
        app_name="x", agent=orchestrator.build_agent(specialists), session_service=sessions
    )
    session = await sessions.create_session(app_name="x", user_id="user-a")
    message = types.Content(role="user", parts=[types.Part(text="APP-0001 の状況は？")])
    started = time.monotonic()
    texts: list[str] = []
    try:
        async for event in runner.run_async(
            user_id="user-a", session_id=session.id, new_message=message
        ):
            if event.content and event.content.parts:
                texts += [p.text for p in event.content.parts if p.text]
        result = (texts[-1] if texts else "")[:100]
    except Exception as exc:
        result = f"raised {type(exc).__name__}: {exc}"[:150]
    print(f"timeout={timeout} -> {time.monotonic() - started:.1f}s {result}")


def main() -> None:
    fault_file = Path(tempfile.mkdtemp()) / "faults.json"
    os.environ["FAULT_FILE"] = str(fault_file)
    os.environ["MODEL_BACKEND"] = "stub"
    delay = faults.Fault(point="model", kind="delay", seconds=6, target="status_agent")
    faults.activate(fault_file, [delay])
    for limit in (None, 3.0):
        asyncio.run(run(limit))


if __name__ == "__main__":
    main()
