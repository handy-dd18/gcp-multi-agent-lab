"""Where session and memory state lives (REQ-STA-01, REQ-LOC-03).

SESSION_BACKEND: memory | sqlite | firestore | managed
MEMORY_BACKEND:  memory | firestore | memory_bank
TASK_STORE:      memory | sqlite | sql (A2A task store; there is no Firestore version, ADR-0009)
`managed` and `memory_bank` need Agent Platform and are added in T-20.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from a2a.server.tasks import InMemoryTaskStore, TaskStore
from google.adk.events.event import Event
from google.adk.memory import BaseMemoryService, InMemoryMemoryService
from google.adk.sessions import BaseSessionService, InMemorySessionService
from google.adk.sessions.base_session_service import GetSessionConfig, ListSessionsResponse
from google.adk.sessions.session import Session

from . import faults

SESSION_BACKENDS = ("memory", "sqlite", "firestore", "managed")
MEMORY_BACKENDS = ("memory", "firestore", "memory_bank")
DEFAULT_SQLITE_PATH = "state/sessions.db"
DEFAULT_FIRESTORE_PROJECT = "demo-lab"


class StateConfigError(ValueError):
    pass


def _choice(env: str, allowed: tuple[str, ...]) -> str:
    value = os.environ.get(env, "memory")
    if value not in allowed:
        raise StateConfigError(f"{env} must be one of {allowed}: {value}")
    return value


def _firestore_client() -> Any:
    from google.cloud import firestore

    # With FIRESTORE_EMULATOR_HOST set, the client talks to the emulator and needs no credentials.
    project = os.environ.get("GOOGLE_CLOUD_PROJECT", DEFAULT_FIRESTORE_PROJECT)
    return firestore.AsyncClient(project=project)


class FaultySessionService(BaseSessionService):
    """Wraps a session service and injects faults at the `session_store` point. A fault whose
    `target` is an operation name (for example `append_event`) affects only that operation."""

    def __init__(self, inner: BaseSessionService) -> None:
        super().__init__()
        self.inner = inner

    async def create_session(self, **kwargs: Any) -> Session:
        await faults.ainject(faults.POINT_SESSION_STORE, target="create_session")
        return await self.inner.create_session(**kwargs)

    async def get_session(
        self,
        *,
        app_name: str,
        user_id: str,
        session_id: str,
        config: GetSessionConfig | None = None,
    ) -> Session | None:
        await faults.ainject(faults.POINT_SESSION_STORE, target="get_session")
        return await self.inner.get_session(
            app_name=app_name, user_id=user_id, session_id=session_id, config=config
        )

    async def list_sessions(
        self, *, app_name: str, user_id: str | None = None
    ) -> ListSessionsResponse:
        await faults.ainject(faults.POINT_SESSION_STORE, target="list_sessions")
        return await self.inner.list_sessions(app_name=app_name, user_id=user_id)

    async def delete_session(self, *, app_name: str, user_id: str, session_id: str) -> None:
        await faults.ainject(faults.POINT_SESSION_STORE, target="delete_session")
        await self.inner.delete_session(app_name=app_name, user_id=user_id, session_id=session_id)

    async def append_event(self, session: Session, event: Event) -> Event:
        await faults.ainject(faults.POINT_SESSION_STORE, target="append_event")
        if faults.dropped(faults.POINT_SESSION_STORE, target="append_event"):
            return event  # the write is lost and the caller is told it succeeded
        return await self.inner.append_event(session, event)


def build_session_service(*, with_faults: bool = True) -> BaseSessionService:
    backend = _choice("SESSION_BACKEND", SESSION_BACKENDS)
    service: BaseSessionService
    if backend == "memory":
        service = InMemorySessionService()
    elif backend == "sqlite":
        from google.adk.sessions import DatabaseSessionService

        path = Path(os.environ.get("SQLITE_PATH", DEFAULT_SQLITE_PATH)).resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        service = DatabaseSessionService(f"sqlite+aiosqlite:///{path}")
    elif backend == "firestore":
        from google.adk.integrations.firestore import FirestoreSessionService

        service = FirestoreSessionService(client=_firestore_client())
    else:
        raise StateConfigError("SESSION_BACKEND=managed is added in T-20 (cloud check)")
    return FaultySessionService(service) if with_faults else service


def build_memory_service() -> BaseMemoryService:
    backend = _choice("MEMORY_BACKEND", MEMORY_BACKENDS)
    if backend == "memory":
        return InMemoryMemoryService()
    if backend == "firestore":
        from google.adk.integrations.firestore import FirestoreMemoryService

        return FirestoreMemoryService(client=_firestore_client())
    raise StateConfigError("MEMORY_BACKEND=memory_bank is added in T-20 (cloud check)")


TASK_STORES = ("memory", "sqlite", "sql")
DEFAULT_TASK_SQLITE_PATH = "state/tasks.db"


class FaultyTaskStore(TaskStore):
    """Wraps a task store and injects faults at the `task_store` point."""

    def __init__(self, inner: TaskStore) -> None:
        self.inner = inner

    async def save(self, task: Any, context: Any = None) -> None:
        await faults.ainject(faults.POINT_TASK_STORE)
        await self.inner.save(task, context)

    async def get(self, task_id: str, context: Any = None) -> Any:
        await faults.ainject(faults.POINT_TASK_STORE)
        return await self.inner.get(task_id, context)

    async def list(self, params: Any, context: Any = None) -> Any:
        await faults.ainject(faults.POINT_TASK_STORE)
        return await self.inner.list(params, context)

    async def delete(self, task_id: str, context: Any = None) -> None:
        await faults.ainject(faults.POINT_TASK_STORE)
        await self.inner.delete(task_id, context)


def build_task_store(*, with_faults: bool = True) -> TaskStore:
    """TASK_STORE: memory | sqlite | sql. `sql` reads TASK_DB_URL (a SQLAlchemy async URL,
    for example postgresql+asyncpg://...); its driver is installed for T-24."""
    backend = _choice("TASK_STORE", TASK_STORES)
    store: TaskStore
    if backend == "memory":
        store = InMemoryTaskStore()
    else:
        from a2a.server.tasks import DatabaseTaskStore
        from sqlalchemy.ext.asyncio import create_async_engine

        if backend == "sqlite":
            path = Path(os.environ.get("TASK_SQLITE_PATH", DEFAULT_TASK_SQLITE_PATH)).resolve()
            path.parent.mkdir(parents=True, exist_ok=True)
            url = f"sqlite+aiosqlite:///{path}"
        else:
            url = os.environ.get("TASK_DB_URL", "")
            if not url:
                raise StateConfigError("TASK_STORE=sql needs TASK_DB_URL")
        store = DatabaseTaskStore(create_async_engine(url))
    return FaultyTaskStore(store) if with_faults else store
