"""The managed A2aAgent wrapper, run locally (T-19). No cloud access: `set_up()` only builds
routes, and the model is the stub."""

from __future__ import annotations

import json

import pytest
from google.cloud import aiplatform
from starlette.applications import Starlette
from starlette.testclient import TestClient

from expense.common.runtime_a2a import runtime_a2a_agent


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("MODEL_BACKEND", "stub")
    monkeypatch.setenv("TASK_STORE", "memory")
    monkeypatch.setenv("SESSION_BACKEND", "memory")
    monkeypatch.setenv("TRUST_CALLER_USER_ID", "true")  # U-9: the id comes in the metadata
    # set_up() exports these; restore them afterwards.
    for name in ("GOOGLE_GENAI_USE_VERTEXAI", "GOOGLE_CLOUD_PROJECT", "GOOGLE_CLOUD_LOCATION"):
        monkeypatch.setenv(name, "")
    aiplatform.init(project="local-test", location="us-central1")
    agent = runtime_a2a_agent("status_agent")
    agent.set_up()
    return Starlette(routes=agent.rest_routes), agent


def test_card_is_served_at_the_a2a_prefix(app):
    client = TestClient(app[0])
    for path in ("/a2a/card", "/a2a/v1/card"):
        reply = client.get(path)
        assert reply.status_code == 200, path
        assert reply.json()["name"] == "status_agent"


def test_card_url_points_at_the_runtime_resource(app):
    url = app[1].agent_card.supported_interfaces[0].url
    assert url.endswith("/a2a") and "reasoningEngines" in url


def test_message_send_runs_the_status_agent(app):
    body = {
        "message": {
            "messageId": "m-1",
            "role": "ROLE_USER",
            "parts": [{"text": "APP-0002 の状況は？"}],
        },
        "metadata": {"user_id": "user-a"},  # request-level metadata, as the client sends it
    }
    reply = TestClient(app[0]).post("/a2a/message:send", json=body, headers={"A2A-Version": "1.0"})
    assert reply.status_code == 200, reply.text
    task = reply.json()["task"]
    assert task["status"]["state"] == "TASK_STATE_COMPLETED"
    assert "差戻し" in json.dumps(task, ensure_ascii=False)


def test_task_store_builder_is_used(app):
    from a2a.server.tasks import InMemoryTaskStore

    store = app[1].task_store
    assert not isinstance(store, InMemoryTaskStore)  # wrapped by FaultyTaskStore
    assert isinstance(store.inner, InMemoryTaskStore)


def test_unknown_role_is_rejected():
    with pytest.raises(ValueError):
        runtime_a2a_agent("nobody")


async def test_remote_a2a_agent_can_call_the_rest_binding(app):
    """U-7 (local part): ADK's client for the orchestrator talks to the HTTP+JSON server that
    A2aAgent builds. On Agent Runtime the card URL is the runtime's; here it is pointed at the
    in-process app."""
    import httpx
    from google.adk.agents.remote_a2a_agent import RemoteA2aAgent

    from .test_specialists import ask

    routes_app, agent = app
    agent.agent_card.supported_interfaces[0].url = "http://testserver/a2a"
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=routes_app))
    remote = RemoteA2aAgent(
        name="status_agent",
        agent_card=agent.agent_card,
        httpx_client=client,
        a2a_request_meta_provider=lambda ctx, msg: {"user_id": ctx.user_id},
        timeout=10.0,
    )
    assert "差戻し" in await ask(remote, "APP-0002 の状況は？", user_id="user-a")


def test_card_url_for_runtime_and_local_servers():
    from expense.common.a2a_support import AGENT_CARD_PATH, card_url

    assert card_url("http://127.0.0.1:8101/") == "http://127.0.0.1:8101" + AGENT_CARD_PATH
    runtime = "https://us-central1-aiplatform.googleapis.com/v1beta1/projects/p/locations/l/reasoningEngines/1/a2a"
    assert card_url(runtime) == runtime + "/v1/card"


def test_google_bearer_auth_adds_the_token():
    import httpx

    from expense.common.a2a_support import GoogleBearerAuth

    class Creds:
        valid = True
        token = "tok"

    auth = GoogleBearerAuth(Creds())
    request = next(auth.auth_flow(httpx.Request("GET", "http://x/")))
    assert request.headers["Authorization"] == "Bearer tok"
