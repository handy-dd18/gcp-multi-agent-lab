"""Three real processes talking A2A on localhost (T-07)."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

from expense.common.a2a_support import AGENT_CARD_PATH, remote_specialist
from expense.orchestrator import build_agent

from .test_specialists import ask

ROOT = Path(__file__).resolve().parent.parent


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start(role: str, port: int, env: dict[str, str]) -> subprocess.Popen:
    full = {**os.environ, **env, "AGENT_ROLE": role, "PORT": str(port), "MODEL_BACKEND": "stub"}
    return subprocess.Popen(
        [sys.executable, "-m", "server.main"], cwd=ROOT, env=full, stderr=subprocess.PIPE
    )


def wait_ready(url: str, proc: subprocess.Popen, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(proc.stderr.read().decode())
        try:
            if httpx.get(url + AGENT_CARD_PATH, timeout=1.0).status_code == 200:
                return
        except httpx.HTTPError:
            time.sleep(0.2)
    raise TimeoutError(url)


def launch(env: dict[str, str]) -> Iterator[dict[str, str]]:
    ports = {"policy_agent": free_port(), "status_agent": free_port()}
    procs = [start(name, port, env) for name, port in ports.items()]
    result = {name: f"http://127.0.0.1:{port}" for name, port in ports.items()}
    try:
        for name, proc in zip(ports, procs, strict=True):
            wait_ready(result[name], proc)
        yield result
    finally:
        for proc in procs:
            proc.terminate()
            proc.wait(timeout=10)


@pytest.fixture(scope="module")
def urls() -> Iterator[dict[str, str]]:
    """Specialists that trust the caller's user_id (REQ-STA-02)."""
    yield from launch({"TRUST_CALLER_USER_ID": "true"})


@pytest.fixture(scope="module")
def untrusting_urls() -> Iterator[dict[str, str]]:
    """Specialists in the default configuration: ADK ignores an unauthenticated user_id."""
    yield from launch({})


async def test_uc1_over_a2a(urls):
    agent = build_agent([remote_specialist(n, u) for n, u in urls.items()])
    assert "POL-002" in await ask(agent, "宿泊費の上限を教えて")


async def test_uc3_over_a2a(urls):
    agent = build_agent([remote_specialist(n, u) for n, u in urls.items()])
    answer = await ask(agent, "交通費の規程と、私の申請の状況を教えて")
    assert "POL-001" in answer
    assert "APP-0001" in answer


def test_orchestration_mode_switches_specialists(monkeypatch):
    from google.adk.agents.remote_a2a_agent import RemoteA2aAgent
    from google.adk.tools import AgentTool

    from expense.common.a2a_support import build_role_agent

    def specialist_types() -> dict[str, type]:
        tools = build_role_agent("orchestrator").tools
        return {t.name: type(t.agent) for t in tools if isinstance(t, AgentTool)}

    monkeypatch.setenv("ORCHESTRATION_MODE", "remote")
    remote = specialist_types()
    monkeypatch.setenv("ORCHESTRATION_MODE", "sub_agents")
    local = specialist_types()

    assert set(remote) == set(local) == {"policy_agent", "status_agent"}
    assert all(t is RemoteA2aAgent for t in remote.values())
    assert not any(t is RemoteA2aAgent for t in local.values())


async def test_default_server_ignores_the_callers_user_id(untrusting_urls):
    """U-9: without TRUST_CALLER_USER_ID, status_agent runs as A2A_USER_<context_id>."""
    agent = build_agent([remote_specialist(n, u) for n, u in untrusting_urls.items()])
    answer = await ask(agent, "私の申請の状況を教えて")
    assert "APP-0001" not in answer
    assert '\\"applications\\": []' in answer


async def test_other_users_application_stays_hidden_over_a2a(urls):
    agent = build_agent([remote_specialist(n, u) for n, u in urls.items()])
    answer = await ask(agent, "APP-0001 の状況は？", user_id="user-b")
    assert "承認待ち" not in answer


async def test_orchestrator_process_in_remote_mode(urls):
    """The third process: an orchestrator that itself is published over A2A."""

    port = free_port()
    env = {
        "ORCHESTRATION_MODE": "remote",
        "POLICY_AGENT_URL": urls["policy_agent"],
        "STATUS_AGENT_URL": urls["status_agent"],
    }
    proc = start("orchestrator", port, env)
    url = f"http://127.0.0.1:{port}"
    try:
        wait_ready(url, proc)
        client = remote_specialist("orchestrator", url)
        assert "POL-002" in await ask(client, "宿泊費の上限を教えて")
    finally:
        proc.terminate()
        proc.wait(timeout=10)


async def test_token_check_rejects_calls_without_an_accepted_token(tmp_path, monkeypatch):
    from starlette.applications import Starlette
    from starlette.middleware.base import BaseHTTPMiddleware
    from starlette.responses import PlainTextResponse
    from starlette.routing import Route
    from starlette.testclient import TestClient

    from expense.common import a2a_support

    tokens = tmp_path / "tokens.txt"
    tokens.write_text("good\n", encoding="utf-8")
    monkeypatch.setenv(a2a_support.ACCEPTED_TOKENS_FILE_ENV, str(tokens))

    async def ok(request):
        return PlainTextResponse("ok")

    app = Starlette(routes=[Route("/", ok, methods=["GET", "POST"])])
    app.add_middleware(BaseHTTPMiddleware, dispatch=a2a_support._require_token)
    client = TestClient(app)

    assert client.get("/").status_code == 200  # the agent card stays public
    assert client.post("/").status_code == 403
    assert client.post("/", headers={"Authorization": "Bearer good"}).status_code == 200
    tokens.write_text("", encoding="utf-8")  # revoke
    assert client.post("/", headers={"Authorization": "Bearer good"}).status_code == 403
