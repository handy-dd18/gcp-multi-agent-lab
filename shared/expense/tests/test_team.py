"""Spec 003, local: the directory, the relay API and the gate, with the stub model."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from expense.team import agent as team_agent
from expense.team.authz import Owner, Principal, StaticDirectory, allowed_agents, can_access
from expense.team.backend import LocalBackend, is_missing, message_of
from web.app import create_app

PEOPLE = {
    "a": Principal("emp-a", "A", "sales", "member"),
    "b": Principal("emp-b", "B", "sales", "member"),
    "c": Principal("emp-c", "C", "sales", "manager"),
    "d": Principal("emp-d", "D", "accounting", "member"),
    "e": Principal("emp-e", "E", "accounting", "manager"),
}
SALES_MEMBER = "/api/conversations/sales/member"
SALES_MANAGER = "/api/conversations/sales/manager"
STATUS = "私の申請の状況を教えて"


def auth(who: str) -> dict[str, str]:
    return {"Authorization": f"Bearer token-{who}"}


def verify(token: str) -> str:
    if not token.startswith("token-"):
        raise ValueError(token)
    return token.removeprefix("token-")


def make(gate: str = "owner") -> tuple[TestClient, StaticDirectory, LocalBackend]:
    directory = StaticDirectory(dict(PEOPLE))
    backend = LocalBackend(team_agent.build_agent())
    app = create_app(verify, directory, backend, team_agent.state_delta, gate=gate)
    return TestClient(app), directory, backend


def new(client: TestClient, who: str, base: str) -> str:
    r = client.post(base, headers=auth(who))
    assert r.status_code == 200, r.text
    return f"{base}/{r.json()['session_id']}"


def ask(client: TestClient, who: str, url: str, text: str) -> str:
    r = client.post(f"{url}/messages", headers=auth(who), json={"text": text})
    assert r.status_code == 200, r.text
    return json.dumps(r.json(), ensure_ascii=False)


@pytest.mark.parametrize(
    ("who", "team", "role", "expected"),
    [
        ("a", "sales", "member", True),
        ("c", "sales", "member", True),
        ("c", "sales", "manager", True),
        ("a", "sales", "manager", False),
        ("a", "accounting", "member", False),
        ("e", "sales", "member", False),
        ("c", "sales", "owner", False),
        ("c", "hr", "member", False),
    ],
)
def test_conversation_access(who, team, role, expected):
    assert can_access(PEOPLE[who], Owner(team, role)) is expected


def test_allowed_agents_follow_the_conversation_owner():
    directory = StaticDirectory(dict(PEOPLE))
    member, manager = Owner("sales", "member"), Owner("sales", "manager")
    assert allowed_agents(directory, PEOPLE["c"], member) == ["policy_agent"]
    assert allowed_agents(directory, PEOPLE["c"], manager) == ["policy_agent", "status_agent"]
    assert allowed_agents(directory, PEOPLE["a"], member, "ui_only") == [
        "policy_agent",
        "status_agent",
    ]


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer forged"}])
def test_every_conversation_route_needs_a_valid_token(headers):
    client, *_ = make()
    for method, path in [
        ("get", "/api/me"),
        ("get", SALES_MEMBER),
        ("post", SALES_MEMBER),
        ("get", f"{SALES_MEMBER}/x"),
        ("post", f"{SALES_MEMBER}/x/messages"),
        ("post", f"{SALES_MEMBER}/x/memory"),
    ]:
        assert getattr(client, method)(path, headers=headers).status_code == 401, path


def test_ids_in_the_request_are_ignored():
    client, *_ = make()
    url = new(client, "d", "/api/conversations/accounting/member")
    r = client.post(
        f"{url}/messages",
        headers=auth("d"),
        json={"text": STATUS, "user_id": "emp-e", "actor_id": "emp-e", "speaker": "E"},
    )
    answer = json.dumps(r.json(), ensure_ascii=False)
    assert "APP-1004" in answer and "APP-1005" not in answer
    [first, *_] = client.get(url, headers=auth("d")).json()["messages"]
    assert first["speaker"] == "D"


def test_same_role_shares_a_conversation_and_speakers_are_recorded():
    client, *_ = make()
    url = new(client, "a", SALES_MEMBER)
    ask(client, "a", url, "宿泊費の上限を教えて")
    ask(client, "b", url, "交通費の規程は？")
    ask(client, "c", url, "領収書の規程は？")
    messages = client.get(url, headers=auth("b")).json()["messages"]
    assert [m["speaker"] for m in messages if "speaker" in m] == ["A", "B", "C"]


@pytest.mark.parametrize(
    ("who", "base"), [("a", SALES_MANAGER), ("d", SALES_MEMBER), ("e", SALES_MEMBER)]
)
def test_other_roles_and_teams_are_refused(who, base):
    client, *_ = make()
    url = new(client, "c", base)
    assert client.get(base, headers=auth(who)).status_code == 403
    assert client.get(url, headers=auth(who)).status_code == 403
    r = client.post(f"{url}/messages", headers=auth(who), json={"text": "hi"})
    assert r.status_code == 403


def test_a_session_id_does_not_open_under_another_owner():
    client, *_ = make()
    manager = new(client, "c", SALES_MANAGER)
    session_id = manager.rsplit("/", 1)[1]
    r = client.get(f"{SALES_MEMBER}/{session_id}", headers=auth("a"))
    assert r.status_code == 404


def test_manager_conversation_calls_status_agent_as_the_speaker():
    client, *_ = make()
    answer = ask(client, "c", new(client, "c", SALES_MANAGER), STATUS)
    assert "APP-1003" in answer


@pytest.mark.parametrize("who", ["a", "c"])
def test_member_conversation_never_calls_status_agent(who):
    client, *_ = make()
    answer = ask(client, who, new(client, who, SALES_MEMBER), STATUS)
    assert "使えません" in answer
    assert "APP-100" not in answer


def test_ui_only_leaks_through_the_api_and_the_shared_history():
    client, *_ = make("ui_only")
    url = new(client, "a", SALES_MEMBER)
    assert "APP-1001" in ask(client, "a", url, STATUS)  # direct API call
    ask(client, "c", url, STATUS)
    history = json.dumps(client.get(url, headers=auth("b")).json(), ensure_ascii=False)
    assert "APP-1003" in history  # the manager's application, read by a member


def test_shared_history_still_shows_the_speakers_own_records_to_peers():
    """Not covered by REQ-AGT-03: both accounting roles may use status_agent."""
    client, *_ = make()
    url = new(client, "d", "/api/conversations/accounting/member")
    ask(client, "e", url, STATUS)
    history = json.dumps(client.get(url, headers=auth("d")).json(), ensure_ascii=False)
    assert "APP-1005" in history


async def test_per_message_values_are_not_stored_in_the_session():
    _, _, backend = make()
    session_id = await backend.create("sales.manager")
    delta = team_agent.state_delta("emp-c", ["status_agent"])
    await backend.send("sales.manager", session_id, STATUS, delta, "C")
    session = await backend._session("sales.manager", session_id)
    assert not [k for k in session.state if k.startswith("temp:")]


async def test_nothing_passed_means_nothing_allowed():
    _, _, backend = make()
    session_id = await backend.create("sales.manager")
    out = await backend.send("sales.manager", session_id, STATUS, {}, "C")
    assert "使えません" in json.dumps(out, ensure_ascii=False)


def test_a_transfer_applies_to_the_next_request():
    client, directory, _ = make()
    url = new(client, "a", SALES_MEMBER)
    directory.users["a"] = Principal("emp-a", "A", "accounting", "member")
    assert client.get(url, headers=auth("a")).status_code == 403
    del directory.users["a"]
    assert client.get("/api/me", headers=auth("a")).status_code == 403


def test_memory_stays_with_its_owner():
    client, *_ = make()
    note = "宿泊先の領収書は会社名の宛名でもらう"
    url = new(client, "a", SALES_MEMBER)
    ask(client, "a", url, note)
    assert client.post(f"{url}/memory", headers=auth("a")).status_code == 200
    other = "/api/conversations/accounting/manager"
    assert note not in recall(client, "e", other)
    # A manager in the member conversation reads the member group's memory (REQ-MEM-02).
    assert note in recall(client, "c", SALES_MEMBER)
    assert note not in recall(client, "c", SALES_MANAGER)


def recall(client: TestClient, who: str, base: str) -> str:
    """What load_memory returned in a new conversation (the query itself repeats the note)."""
    url = new(client, who, base)
    r = client.post(f"{url}/messages", headers=auth(who), json={"text": "以前の話を教えて"})
    results = [x for m in r.json()["messages"] for x in m.get("results", [])]
    assert [x["name"] for x in results] == ["load_memory"]
    return json.dumps(results, ensure_ascii=False)


@pytest.mark.parametrize(
    ("status", "body", "missing"),
    [
        (400, "Session 1 does not belong to user sales.member.", True),
        (400, "404 NOT_FOUND", True),
        (400, "403 PERMISSION_DENIED aiplatform.sessions.get", False),
        (500, "does not belong to user", False),
    ],
)
def test_only_a_missing_session_is_not_found(status, body, missing):
    assert is_missing(status, body) is missing


def test_stored_events_of_agent_runtime_are_camel_case():
    stored = {
        "author": "user",
        "content": {"parts": [{"text": "hi"}]},
        "customMetadata": {"speaker": "C"},
    }
    assert message_of(stored) == {"author": "user", "text": "hi", "speaker": "C"}
    call = {"author": "o", "content": {"parts": [{"functionCall": {"name": "x", "args": {}}}]}}
    assert message_of(call)["calls"] == [{"name": "x", "args": {}}]
