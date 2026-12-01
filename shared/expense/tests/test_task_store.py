from __future__ import annotations

import pytest
from a2a.server.context import ServerCallContext
from a2a.types import a2a_pb2

from expense.common import faults
from expense.common.faults import Fault
from expense.common.state import FaultyTaskStore, StateConfigError, build_task_store


def make_task(task_id: str = "t-1", context_id: str = "c-1") -> a2a_pb2.Task:
    task = a2a_pb2.Task(id=task_id, context_id=context_id)
    task.status.state = a2a_pb2.TASK_STATE_WORKING
    return task


CTX = ServerCallContext()


async def test_memory_store_roundtrip_and_loses_tasks_on_restart(monkeypatch):
    monkeypatch.setenv("TASK_STORE", "memory")
    store = build_task_store()
    await store.save(make_task(), CTX)
    assert (await store.get("t-1", CTX)).id == "t-1"
    assert await build_task_store().get("t-1", CTX) is None  # a "restart"


async def test_sqlite_store_keeps_tasks_on_restart(monkeypatch, tmp_path):
    monkeypatch.setenv("TASK_STORE", "sqlite")
    monkeypatch.setenv("TASK_SQLITE_PATH", str(tmp_path / "t.db"))
    await build_task_store().save(make_task(), CTX)
    restored = await build_task_store().get("t-1", CTX)  # a new store instance
    assert restored is not None
    assert restored.status.state == a2a_pb2.TASK_STATE_WORKING


async def test_sqlite_store_delete(monkeypatch, tmp_path):
    monkeypatch.setenv("TASK_STORE", "sqlite")
    monkeypatch.setenv("TASK_SQLITE_PATH", str(tmp_path / "t.db"))
    store = build_task_store()
    await store.save(make_task(), CTX)
    await store.delete("t-1", CTX)
    assert await store.get("t-1", CTX) is None


def test_sql_store_needs_url(monkeypatch):
    monkeypatch.setenv("TASK_STORE", "sql")
    monkeypatch.delenv("TASK_DB_URL", raising=False)
    with pytest.raises(StateConfigError, match="TASK_DB_URL"):
        build_task_store()


def test_firestore_task_store_is_not_offered(monkeypatch):
    monkeypatch.setenv("TASK_STORE", "firestore")
    with pytest.raises(StateConfigError):
        build_task_store()


async def test_task_store_fault_is_injected_and_recovered(monkeypatch, fault_file):
    monkeypatch.setenv("TASK_STORE", "memory")
    store = build_task_store()
    assert isinstance(store, FaultyTaskStore)
    faults.activate(fault_file, [Fault(point=faults.POINT_TASK_STORE, kind="error")])
    with pytest.raises(faults.InjectedFault):
        await store.save(make_task(), CTX)
    faults.clear(fault_file)
    await store.save(make_task(), CTX)
