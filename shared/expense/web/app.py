"""The relay API (spec 003): authentication, authorization, then the agent.

Every route except the static screen takes a bearer ID token. The user is decided from the
verified token only; ids in the request are ignored (REQ-AUT-02).
"""

from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from expense.team.authz import (
    GATES,
    Directory,
    Forbidden,
    Owner,
    Principal,
    allowed_agents,
    can_access,
    require_access,
)
from expense.team.backend import Backend, Busy, NotFound

STATIC = Path(__file__).parent / "static"
# Returns the uid of a valid ID token and raises ValueError otherwise.
Verifier = Callable[[str], str]


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


def create_app(
    verify: Verifier,
    directory: Directory,
    backend: Backend,
    state_delta: Callable[[str, list[str]], dict[str, Any]],
    gate: str = "owner",
    api_key: str = "",
) -> FastAPI:
    if gate not in GATES:
        raise ValueError(f"gate must be one of {GATES}: {gate}")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    def principal(authorization: Annotated[str, Header()] = "") -> Principal:
        scheme, _, token = authorization.partition(" ")
        if scheme != "Bearer" or not token:
            raise HTTPException(401, "login required")
        try:
            uid = verify(token)
        except ValueError as exc:
            raise HTTPException(401, "invalid token") from exc
        if (found := directory.principal(uid)) is None:
            raise HTTPException(403, "not registered")
        return found

    def owner(team: str, role: str, who: Annotated[Principal, Depends(principal)]) -> Owner:
        target = Owner(team, role)
        require_access(who, target)
        return target

    @app.exception_handler(Forbidden)
    async def forbidden(_: Request, exc: Forbidden) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=403)

    @app.exception_handler(NotFound)
    async def not_found(_: Request, exc: NotFound) -> JSONResponse:
        return JSONResponse({"detail": "no such conversation"}, status_code=404)

    @app.exception_handler(Busy)
    async def busy(_: Request, exc: Busy) -> JSONResponse:
        return JSONResponse({"detail": "the agent is busy"}, status_code=429)

    @app.get("/")
    def screen() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    @app.get("/config")
    def config() -> dict[str, str]:
        return {"apiKey": api_key}

    @app.get("/api/me")
    def me(who: Annotated[Principal, Depends(principal)]) -> dict[str, Any]:
        owners = [Owner(who.team, r) for r in ("member", "manager")]
        return {
            "name": who.name,
            "team": who.team,
            "role": who.role,
            "conversations": [
                {"team": o.team, "role": o.role, "agents": list(directory.agents(o.id))}
                for o in owners
                if can_access(who, o)
            ],
        }

    base = "/api/conversations/{team}/{role}"

    @app.get(base)
    async def conversations(o: Annotated[Owner, Depends(owner)]) -> dict[str, Any]:
        return {"sessions": await backend.list(o.id)}

    @app.post(base)
    async def create(o: Annotated[Owner, Depends(owner)]) -> dict[str, str]:
        return {"session_id": await backend.create(o.id)}

    @app.get(base + "/{session_id}")
    async def read(session_id: str, o: Annotated[Owner, Depends(owner)]) -> dict[str, Any]:
        return {"messages": await backend.messages(o.id, session_id)}

    @app.post(base + "/{session_id}/messages")
    async def send(
        session_id: str,
        message: Message,
        o: Annotated[Owner, Depends(owner)],
        who: Annotated[Principal, Depends(principal)],
    ) -> dict[str, Any]:
        allowed = allowed_agents(directory, who, o, gate)
        delta = state_delta(who.actor_id, allowed)
        events = await backend.send(o.id, session_id, message.text, delta, who.name)
        return {"messages": events}

    @app.post(base + "/{session_id}/memory")
    async def remember(session_id: str, o: Annotated[Owner, Depends(owner)]) -> dict[str, str]:
        await backend.remember(o.id, session_id)
        return {"status": "ok"}

    return app
