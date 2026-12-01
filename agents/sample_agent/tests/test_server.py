import json

import pytest
from agentplatform.frameworks.adk import AdkApp
from fastapi.testclient import TestClient

from sample_agent.agent import root_agent
from server.contract import CLASS_METHODS, ROUTE_STREAM, ROUTE_UNARY
from server.main import create_app


class FakeAdkApp:
    def create_session(self, *, user_id: str):
        return {"id": "s1", "user_id": user_id}

    def list_sessions(self, *, user_id: str):
        raise TypeError("internal bug")

    async def async_get_session(self, *, user_id: str, session_id: str):
        return {"id": session_id, "user_id": user_id}

    def stream_query(self, *, user_id: str, message: str):
        yield {"content": {"parts": [{"text": f"echo:{message}"}]}}
        yield {"content": {"parts": [{"text": "!"}]}}

    async def async_stream_query(self, *, user_id: str, message: str):
        yield {"content": {"parts": [{"text": message}]}}
        raise RuntimeError("boom")


@pytest.fixture
def client():
    with TestClient(create_app(FakeAdkApp)) as c:
        yield c


def test_health(client):
    assert client.get("/").json() == {"status": "ok"}


def test_unary_sync_and_async(client):
    r = client.post(ROUTE_UNARY, json={"class_method": "create_session", "input": {"user_id": "u"}})
    assert r.status_code == 200
    assert r.json() == {"output": {"id": "s1", "user_id": "u"}}

    r = client.post(
        ROUTE_UNARY,
        json={"class_method": "async_get_session", "input": {"user_id": "u", "session_id": "x"}},
    )
    assert r.json()["output"]["id"] == "x"


def test_stream_ndjson(client):
    r = client.post(
        ROUTE_STREAM,
        json={"class_method": "stream_query", "input": {"user_id": "u", "message": "hi"}},
    )
    lines = [json.loads(line) for line in r.text.splitlines()]
    assert [x["output"]["content"]["parts"][0]["text"] for x in lines] == ["echo:hi", "!"]


def test_stream_error_reported_in_band(client):
    r = client.post(
        ROUTE_STREAM,
        json={"class_method": "async_stream_query", "input": {"user_id": "u", "message": "m"}},
    )
    lines = [json.loads(line) for line in r.text.splitlines()]
    assert lines[0]["output"]["content"]["parts"][0]["text"] == "m"
    assert lines[-1] == {"error": "boom"}


@pytest.mark.parametrize(
    "route,body",
    [
        (ROUTE_UNARY, {"class_method": "stream_query", "input": {}}),  # wrong route
        (ROUTE_UNARY, {"class_method": "__class__", "input": {}}),  # not allow-listed
        (ROUTE_STREAM, {"class_method": "create_session", "input": {}}),
        (ROUTE_UNARY, {"class_method": "create_session", "input": []}),
        (ROUTE_UNARY, {"class_method": "create_session", "input": {"bad": 1}}),
    ],
)
def test_rejects_invalid_requests(client, route, body):
    assert client.post(route, json=body).status_code == 400


def test_contract_methods_exist_on_adk_app():
    ops = AdkApp(agent=root_agent).register_operations()
    for m in CLASS_METHODS:
        assert m["name"] in ops[m["api_mode"]], m


def test_internal_type_error_is_500_not_400(client):
    r = client.post(ROUTE_UNARY, json={"class_method": "list_sessions", "input": {"user_id": "u"}})
    assert r.status_code == 500


def test_stream_rejects_bad_arguments_before_streaming(client):
    r = client.post(ROUTE_STREAM, json={"class_method": "stream_query", "input": {"x": 1}})
    assert r.status_code == 400


def test_declared_but_unimplemented_method_is_501(client):
    r = client.post(ROUTE_UNARY, json={"class_method": "delete_session", "input": {}})
    assert r.status_code == 501
