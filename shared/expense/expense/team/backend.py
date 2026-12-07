"""Where the conversations and the agent live: in this process, or on Agent Runtime."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Protocol

import httpx

APP_NAME = "lab-a06"
log = logging.getLogger(__name__)


class NotFound(Exception):
    pass


class Busy(Exception):
    """Agent Runtime kept answering 429."""


RETRY_WAITS = (5, 15, 30)  # seconds


class Backend(Protocol):
    async def create(self, owner_id: str) -> str: ...

    async def list(self, owner_id: str) -> list[str]: ...

    async def messages(self, owner_id: str, session_id: str) -> list[dict[str, Any]]: ...

    async def send(
        self,
        owner_id: str,
        session_id: str,
        text: str,
        state_delta: dict[str, Any],
        speaker: str,
    ) -> list[dict[str, Any]]: ...

    async def remember(self, owner_id: str, session_id: str) -> None: ...


def _get(item: dict[str, Any], snake: str) -> Any:
    """Streamed events are snake_case; the events of `async_get_session` are camelCase."""
    head, *rest = snake.split("_")
    return item.get(snake) or item.get(head + "".join(w.title() for w in rest))


def message_of(event: dict[str, Any]) -> dict[str, Any] | None:
    """The part of an ADK event (as JSON) that the screen and the measurements show."""
    parts = (event.get("content") or {}).get("parts") or []
    out: dict[str, Any] = {"author": event.get("author")}
    if text := "".join(p.get("text") or "" for p in parts if not p.get("thought")):
        out["text"] = text
    for key, name in (("function_call", "calls"), ("function_response", "results")):
        if found := [f for p in parts if (f := _get(p, key))]:
            out[name] = [
                {k: v for k, v in f.items() if k in ("name", "args", "response")} for f in found
            ]
    if speaker := (_get(event, "custom_metadata") or {}).get("speaker"):
        if event.get("author") == "user":
            out["speaker"] = speaker
    return out if len(out) > 1 else None


def is_missing(status: int, body: str) -> bool:
    """Agent Runtime answers 400 to every failure inside the agent, a denied permission
    included. Only a missing session or another owner's session is "no such conversation"."""
    if status == 404:
        return True
    return status == 400 and ("does not belong to user" in body or "NOT_FOUND" in body)


def _dump(event: Any) -> dict[str, Any]:
    return event.model_dump(mode="json", exclude_none=True)


class LocalBackend:
    def __init__(self, agent: Any) -> None:
        from google.adk.memory import InMemoryMemoryService
        from google.adk.runners import Runner
        from google.adk.sessions import InMemorySessionService

        self.sessions = InMemorySessionService()
        self.memory = InMemoryMemoryService()
        self.runner = Runner(
            app_name=APP_NAME,
            agent=agent,
            session_service=self.sessions,
            memory_service=self.memory,
        )

    async def _session(self, owner_id: str, session_id: str) -> Any:
        session = await self.sessions.get_session(
            app_name=APP_NAME, user_id=owner_id, session_id=session_id
        )
        if session is None:
            raise NotFound(session_id)
        return session

    async def create(self, owner_id: str) -> str:
        return (await self.sessions.create_session(app_name=APP_NAME, user_id=owner_id)).id

    async def list(self, owner_id: str) -> list[str]:
        found = await self.sessions.list_sessions(app_name=APP_NAME, user_id=owner_id)
        return [s.id for s in found.sessions]

    async def messages(self, owner_id: str, session_id: str) -> list[dict[str, Any]]:
        session = await self._session(owner_id, session_id)
        return [m for e in session.events if (m := message_of(_dump(e)))]

    async def send(self, owner_id, session_id, text, state_delta, speaker):
        from google.adk.agents.run_config import RunConfig
        from google.genai import types

        await self._session(owner_id, session_id)
        events = self.runner.run_async(
            user_id=owner_id,
            session_id=session_id,
            new_message=types.Content(role="user", parts=[types.Part(text=text)]),
            state_delta=state_delta,
            run_config=RunConfig(custom_metadata={"speaker": speaker}),
        )
        return [m async for e in events if (m := message_of(_dump(e)))]

    async def remember(self, owner_id: str, session_id: str) -> None:
        await self.memory.add_session_to_memory(await self._session(owner_id, session_id))


class RuntimeBackend:
    """An `AdkApp` on Agent Runtime, called over REST with the relay's own credentials.

    `resource` is `projects/{p}/locations/{l}/reasoningEngines/{id}`. A session is read under
    its owner's `user_id`; the session service rejects another owner's session id.
    """

    def __init__(self, resource: str, auth: httpx.Auth, timeout: float = 120) -> None:
        location = resource.split("/")[3]
        self.url = f"https://{location}-aiplatform.googleapis.com/v1/{resource}"
        self.http = httpx.AsyncClient(auth=auth, timeout=timeout)

    async def _query(self, method: str, **kwargs: Any) -> Any:
        body = {"class_method": method, "input": kwargs}
        for wait in (*RETRY_WAITS, None):
            r = await self.http.post(f"{self.url}:query", json=body)
            if r.status_code != 429:
                break
            if wait is None:
                raise Busy(method)
            log.warning("429 from %s, retrying in %ss", method, wait)
            await asyncio.sleep(wait)
        r.raise_for_status()
        return r.json().get("output")

    async def _session(self, owner_id: str, session_id: str) -> dict[str, Any]:
        try:
            return await self._query("async_get_session", user_id=owner_id, session_id=session_id)
        except httpx.HTTPStatusError as exc:
            if is_missing(exc.response.status_code, exc.response.text):
                raise NotFound(session_id) from exc
            raise

    async def create(self, owner_id: str) -> str:
        return (await self._query("async_create_session", user_id=owner_id))["id"]

    async def list(self, owner_id: str) -> list[str]:
        found = await self._query("async_list_sessions", user_id=owner_id)
        return [s["id"] for s in found.get("sessions", [])]

    async def messages(self, owner_id: str, session_id: str) -> list[dict[str, Any]]:
        session = await self._session(owner_id, session_id)
        return [m for e in session.get("events", []) if (m := message_of(e))]

    async def send(self, owner_id, session_id, text, state_delta, speaker):
        await self._session(owner_id, session_id)
        body = {
            "class_method": "async_stream_query",
            "input": {
                "user_id": owner_id,
                "session_id": session_id,
                "message": text,
                "state_delta": state_delta,
                "run_config": {"custom_metadata": {"speaker": speaker}},
            },
        }
        out = []
        async with self.http.stream("POST", f"{self.url}:streamQuery?alt=sse", json=body) as r:
            r.raise_for_status()
            async for line in r.aiter_lines():
                line = line.removeprefix("data:").strip()
                if not line:
                    continue
                event = json.loads(line)
                if "code" in event and "content" not in event:
                    raise RuntimeError(f"agent runtime error: {event.get('code')}")
                if m := message_of(event):
                    out.append(m)
        return out

    async def remember(self, owner_id: str, session_id: str) -> None:
        session = await self._session(owner_id, session_id)
        await self._query("async_add_session_to_memory", session=session)
