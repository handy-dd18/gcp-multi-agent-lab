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
from google.adk.agents.run_config import RunConfig
from google.adk.runners import Runner
from google.genai import types

from expense.common import faults
from expense.common.a2a_support import (
    A2A_TIMEOUT_ENV,
    ACCEPTED_TOKENS_FILE_ENV,
    AGENT_CARD_PATH,
    CALLER_TOKEN_ENV,
    remote_specialist,
)
from expense.common.state import build_memory_service, build_session_service
from expense.orchestrator import build_agent

from .runner import System
from .scenarios import A2A_TIMEOUT_SECONDS, Scenario
from .usecases import MEMORY_SEED, UseCase

ROOT = Path(__file__).resolve().parent.parent
SPECIALISTS = ("policy_agent", "status_agent")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class LocalSystem(System):
    """mode="remote": specialists are separate A2A processes. mode="sub_agents": they run
    inside this process."""

    def __init__(
        self,
        mode: str = "remote",
        trust_caller_user_id: bool = True,
        model_backend: str = "stub",
        max_llm_calls: int | None = None,
        auth: bool = False,
        a2a_timeout: float = A2A_TIMEOUT_SECONDS,
    ) -> None:
        self.mode = mode
        self.max_llm_calls = max_llm_calls  # per question, for the orchestrator (real model runs)
        self.trust_caller_user_id = trust_caller_user_id
        self.fault_file = Path(tempfile.mkdtemp(prefix="faults-")) / "faults.json"
        self.ports = {name: _free_port() for name in SPECIALISTS}
        self.procs: dict[str, subprocess.Popen] = {}
        self.sessions = None
        self.memory = None
        self._seeded = False
        os.environ[faults.FAULT_FILE_ENV] = str(self.fault_file)
        os.environ[A2A_TIMEOUT_ENV] = str(a2a_timeout)
        os.environ["MODEL_BACKEND"] = model_backend
        os.environ["ORCHESTRATION_MODE"] = mode
        self.auth = auth
        self.token = "caller-token-" + os.urandom(4).hex()
        self.tokens_file = self.fault_file.parent / "accepted_tokens.txt"
        if auth:
            self.tokens_file.write_text(self.token + "\n", encoding="utf-8")
            os.environ[CALLER_TOKEN_ENV] = self.token

    async def _seed_memory(self) -> None:
        """An earlier conversation that the memory service remembers (UC-5)."""
        from google.adk.events.event import Event
        from google.adk.sessions import InMemorySessionService

        sessions = InMemorySessionService()
        session = await sessions.create_session(app_name="experiment", user_id="user-a")
        content = types.Content(role="user", parts=[types.Part(text=MEMORY_SEED)])
        await sessions.append_event(session, Event(author="user", content=content))
        session = await sessions.get_session(
            app_name="experiment", user_id="user-a", session_id=session.id
        )
        await self.memory.add_session_to_memory(session)

    def _url(self, name: str) -> str:
        return f"http://127.0.0.1:{self.ports[name]}"

    def _start(self, name: str) -> None:
        env = {
            **os.environ,
            "AGENT_ROLE": name,
            "PORT": str(self.ports[name]),
            "TRUST_CALLER_USER_ID": "true" if self.trust_caller_user_id else "false",
        }
        if self.auth:
            env[ACCEPTED_TOKENS_FILE_ENV] = str(self.tokens_file)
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
        self.sessions = build_session_service()
        self.memory = build_memory_service()
        self._seeded = False
        return self

    def __exit__(self, *exc: object) -> None:
        for proc in self.procs.values():
            proc.terminate()
            proc.wait(timeout=10)

    async def ask(self, use_case: UseCase) -> str:
        if not self._seeded:
            await self._seed_memory()
            self._seeded = True
        if self.mode == "remote":
            agent = build_agent([remote_specialist(n, self._url(n)) for n in SPECIALISTS])
        else:
            agent = build_agent()
        runner = Runner(
            app_name="experiment",
            agent=agent,
            session_service=self.sessions,
            memory_service=self.memory,
        )
        session = await self.sessions.create_session(
            app_name="experiment", user_id=use_case.user_id
        )
        texts: list[str] = []
        for turn in (*use_case.prior, use_case.question):
            message = types.Content(role="user", parts=[types.Part(text=turn)])
            texts = []  # keep only the answer to the last turn
            run_config = (
                RunConfig(max_llm_calls=self.max_llm_calls) if self.max_llm_calls else RunConfig()
            )
            async for event in runner.run_async(
                user_id=use_case.user_id,
                session_id=session.id,
                new_message=message,
                run_config=run_config,
            ):
                if event.content and event.content.parts:
                    texts.extend(p.text for p in event.content.parts if p.text)
        return "".join(texts)

    async def inject(self, scenario: Scenario) -> None:
        if scenario.faults:
            faults.activate(self.fault_file, list(scenario.faults))
        if scenario.revokes_token:
            self.tokens_file.write_text("", encoding="utf-8")
        if scenario.kills and self.mode == "remote":
            proc = self.procs[scenario.kills]
            proc.terminate()
            proc.wait(timeout=10)

    async def recover(self, scenario: Scenario) -> None:
        faults.clear(self.fault_file)
        if scenario.revokes_token:
            self.tokens_file.write_text(self.token + "\n", encoding="utf-8")
        if scenario.kills and self.mode == "remote":
            self._start(scenario.kills)
