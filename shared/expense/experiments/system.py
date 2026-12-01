"""The local system under test: two specialist processes and an in-process orchestrator."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from google.adk.runners import Runner
from google.genai import types

from expense.common import faults
from expense.common.a2a_support import (
    A2A_TIMEOUT_ENV,
    AGENT_CARD_PATH,
    remote_specialist,
)
from expense.common.state import build_session_service
from expense.orchestrator import build_agent

from .runner import System
from .scenarios import A2A_TIMEOUT_SECONDS, Scenario
from .usecases import UseCase

ROOT = Path(__file__).resolve().parent.parent
SPECIALISTS = ("policy_agent", "status_agent")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class LocalSystem(System):
    """mode="remote": specialists are separate A2A processes. mode="sub_agents": they run
    inside this process."""

    def __init__(self, mode: str = "remote") -> None:
        self.mode = mode
        self.fault_file = Path(tempfile.mkdtemp(prefix="faults-")) / "faults.json"
        self.ports = {name: _free_port() for name in SPECIALISTS}
        self.procs: dict[str, subprocess.Popen] = {}
        os.environ[faults.FAULT_FILE_ENV] = str(self.fault_file)
        os.environ[A2A_TIMEOUT_ENV] = str(A2A_TIMEOUT_SECONDS)
        os.environ["MODEL_BACKEND"] = "stub"
        os.environ["ORCHESTRATION_MODE"] = mode

    def _url(self, name: str) -> str:
        return f"http://127.0.0.1:{self.ports[name]}"

    def _start(self, name: str) -> None:
        env = {
            **os.environ,
            "AGENT_ROLE": name,
            "PORT": str(self.ports[name]),
            "TRUST_CALLER_USER_ID": "true",
        }
        self.procs[name] = subprocess.Popen(
            [sys.executable, "-m", "server.main"], cwd=ROOT, env=env, stderr=subprocess.DEVNULL
        )
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                if httpx.get(self._url(name) + AGENT_CARD_PATH, timeout=1.0).status_code == 200:
                    return
            except httpx.HTTPError:
                time.sleep(0.2)
        raise TimeoutError(f"{name} did not start")

    def __enter__(self) -> LocalSystem:
        if self.mode == "remote":
            for name in SPECIALISTS:
                self._start(name)
        return self

    def __exit__(self, *exc: object) -> None:
        for proc in self.procs.values():
            proc.terminate()
            proc.wait(timeout=10)

    async def ask(self, use_case: UseCase) -> str:
        if self.mode == "remote":
            agent = build_agent([remote_specialist(n, self._url(n)) for n in SPECIALISTS])
        else:
            agent = build_agent()
        service = build_session_service()
        runner = Runner(app_name="experiment", agent=agent, session_service=service)
        session = await service.create_session(app_name="experiment", user_id=use_case.user_id)
        message = types.Content(role="user", parts=[types.Part(text=use_case.question)])
        texts: list[str] = []
        async for event in runner.run_async(
            user_id=use_case.user_id, session_id=session.id, new_message=message
        ):
            if event.content and event.content.parts:
                texts.extend(p.text for p in event.content.parts if p.text)
        return "".join(texts)

    async def inject(self, scenario: Scenario) -> None:
        if scenario.faults:
            faults.activate(self.fault_file, list(scenario.faults))
        if scenario.kills and self.mode == "remote":
            proc = self.procs[scenario.kills]
            proc.terminate()
            proc.wait(timeout=10)

    async def recover(self, scenario: Scenario) -> None:
        faults.clear(self.fault_file)
        if scenario.kills and self.mode == "remote":
            self._start(scenario.kills)
