from __future__ import annotations

import os

import pytest
from google.adk.events.event import Event
from google.genai import types

from expense.common import faults
from expense.common.faults import Fault
from expense.common.state import (
    FaultySessionService,
    StateConfigError,
    build_memory_service,
    build_session_service,
)

APP, USER = "app", "user-a"


def message_event(text: str) -> Event:
    return Event(author="user", content=types.Content(role="user", parts=[types.Part(text=text)]))


async def write(service) -> str:
    session = await service.create_session(app_name=APP, user_id=USER, state={"k": "v"})
    await service.append_event(session, message_event("こんにちは"))
    return session.id


async def read(service, session_id: str):
    return await service.get_session(app_name=APP, user_id=USER, session_id=session_id)


async def test_memory_backend_loses_session_on_restart(monkeypatch):
    monkeypatch.setenv("SESSION_BACKEND", "memory")
    session_id = await write(build_session_service())
    assert await read(build_session_service(), session_id) is None  # a "restart"


async def test_sqlite_backend_keeps_session_on_restart(monkeypatch, tmp_path):
    monkeypatch.setenv("SESSION_BACKEND", "sqlite")
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "s.db"))
    session_id = await write(build_session_service())
    restored = await read(build_session_service(), session_id)  # a new service instance
    assert restored is not None
    assert restored.state["k"] == "v"
    assert len(restored.events) == 1


@pytest.mark.skipif(
    not os.environ.get("FIRESTORE_EMULATOR_HOST"), reason="needs the Firestore emulator (U-13)"
)
async def test_firestore_backend_keeps_session_on_restart(monkeypatch):
    monkeypatch.setenv("SESSION_BACKEND", "firestore")
    session_id = await write(build_session_service())
    restored = await read(build_session_service(), session_id)
    assert restored is not None
    assert len(restored.events) == 1


def test_unknown_backend_is_rejected(monkeypatch):
    monkeypatch.setenv("SESSION_BACKEND", "redis")
    with pytest.raises(StateConfigError):
        build_session_service()


def test_managed_backend_is_not_available_locally(monkeypatch):
    monkeypatch.setenv("SESSION_BACKEND", "managed")
    with pytest.raises(StateConfigError, match="T-20"):
        build_session_service()


def test_memory_backend_default(monkeypatch):
    monkeypatch.delenv("MEMORY_BACKEND", raising=False)
    assert build_memory_service() is not None


async def test_session_store_fault_is_injected_and_recovered(monkeypatch, fault_file):
    monkeypatch.setenv("SESSION_BACKEND", "memory")
    service = build_session_service()
    assert isinstance(service, FaultySessionService)
    faults.activate(fault_file, [Fault(point=faults.POINT_SESSION_STORE, kind="error")])
    with pytest.raises(faults.InjectedFault):
        await service.create_session(app_name=APP, user_id=USER)
    faults.clear(fault_file)
    assert await service.create_session(app_name=APP, user_id=USER) is not None
