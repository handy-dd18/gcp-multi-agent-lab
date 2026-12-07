"""A2A publishing and calling helpers (REQ-ARC-02)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import httpx
from google.adk.a2a import _compat
from google.adk.a2a.converters.request_converter import convert_a2a_request_to_agent_run_request
from google.adk.agents import BaseAgent
from google.adk.agents.remote_a2a_agent import RemoteA2aAgent
from starlette.applications import Starlette
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import PlainTextResponse

from . import call_trace, faults

ROLES = ("orchestrator", "policy_agent", "status_agent")
ORCHESTRATION_MODES = ("remote", "sub_agents")
AGENT_CARD_PATH = "/.well-known/agent-card.json"

DEFAULT_URLS = {
    "policy_agent": "http://127.0.0.1:8101",
    "status_agent": "http://127.0.0.1:8102",
}
URL_ENV = {"policy_agent": "POLICY_AGENT_URL", "status_agent": "STATUS_AGENT_URL"}


def orchestration_mode() -> str:
    value = os.environ.get("ORCHESTRATION_MODE", "sub_agents")
    if value not in ORCHESTRATION_MODES:
        raise ValueError(f"ORCHESTRATION_MODE must be one of {ORCHESTRATION_MODES}: {value}")
    return value


def specialist_url(name: str) -> str:
    return os.environ.get(URL_ENV[name], DEFAULT_URLS[name]).rstrip("/")


A2A_TIMEOUT_ENV = "A2A_TIMEOUT_SECONDS"
DEFAULT_A2A_TIMEOUT = 600.0  # ADK default; shorten it for experiments
USER_ID_KEY = "user_id"
TRUST_CALLER_USER_ID_ENV = "TRUST_CALLER_USER_ID"


def user_id_meta(context: Any, message: Any) -> dict[str, Any]:
    """Client side: attach the end user's id to every A2A request (REQ-STA-02)."""
    return {USER_ID_KEY: context.user_id}


A2A_AUTH_ENV = "A2A_AUTH"  # "google": send an ADC bearer token (Agent Runtime requires IAM)
RUNTIME_CARD_PATH = "/v1/card"  # under .../reasoningEngines/<id>/a2a on Agent Runtime


def card_url(base: str) -> str:
    """The agent card URL for a specialist's base URL. A managed A2aAgent on Agent Runtime
    serves the authenticated card at <resource>/a2a/v1/card; a local server at /.well-known."""
    base = base.rstrip("/")
    return base + (RUNTIME_CARD_PATH if base.endswith("/a2a") else AGENT_CARD_PATH)


class GoogleBearerAuth(httpx.Auth):
    """Adds `Authorization: Bearer <ADC access token>` to every request."""

    def __init__(self, credentials: Any | None = None) -> None:
        if credentials is None:
            import google.auth

            credentials, _ = google.auth.default(
                scopes=["https://www.googleapis.com/auth/cloud-platform"]
            )
        self._credentials = credentials

    def auth_flow(self, request: httpx.Request) -> Any:
        if not self._credentials.valid:
            from google.auth.transport.requests import Request as AuthRequest

            self._credentials.refresh(AuthRequest())
        request.headers["Authorization"] = f"Bearer {self._credentials.token}"
        yield request


def _specialist_http_client(timeout: float, target: str = "") -> httpx.AsyncClient | None:
    if os.environ.get(A2A_AUTH_ENV, "").lower() != "google":
        return None
    transport = call_trace.TracingTransport(target) if call_trace.enabled() else None
    return httpx.AsyncClient(
        auth=GoogleBearerAuth(), timeout=httpx.Timeout(timeout), transport=transport
    )


CALLER_TOKEN_ENV = "A2A_CALLER_TOKEN"  # client side: the bearer token to present
ACCEPTED_TOKENS_FILE_ENV = "A2A_ACCEPTED_TOKENS_FILE"  # server side: one accepted token per line


def remote_specialist(name: str, url: str | None = None) -> RemoteA2aAgent:
    """A client for a specialist published over A2A. Its name must equal the local agent's,
    so that the orchestrator's tool names do not depend on the mode."""
    base = url or specialist_url(name)
    timeout = float(os.environ.get(A2A_TIMEOUT_ENV, DEFAULT_A2A_TIMEOUT))
    token = os.environ.get(CALLER_TOKEN_ENV)
    client = _specialist_http_client(timeout, name)
    if client is None and token:
        client = httpx.AsyncClient(timeout=timeout, headers={"Authorization": f"Bearer {token}"})
    return RemoteA2aAgent(
        name=name,
        agent_card=card_url(base),
        a2a_request_meta_provider=user_id_meta,
        timeout=timeout,
        httpx_client=client,
    )


def _accepted_tokens() -> set[str]:
    path = Path(os.environ[ACCEPTED_TOKENS_FILE_ENV])
    return set(path.read_text(encoding="utf-8").split()) if path.exists() else set()


async def _require_token(request: Request, call_next: Any) -> Any:
    """Lab only (auth_denied, local): A2A calls (POST) must carry an accepted bearer token.
    The agent card (GET) stays public. Emptying the accepted-tokens file revokes the caller
    without restarting the server, as removing a role does in the cloud."""
    if request.method == "POST":
        sent = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not sent or sent not in _accepted_tokens():
            return PlainTextResponse("caller is not authorized", status_code=403)
    return await call_next(request)


def trusting_request_converter(request: Any, part_converter: Any) -> Any:
    """Server side: use the caller's user_id from the request metadata.

    ADK ignores a user name that the A2A server did not authenticate, and runs the request as
    A2A_USER_<context_id> instead. This converter takes the id from the metadata, so it is a
    claim by the caller. It is enabled only by TRUST_CALLER_USER_ID=true, for a server that
    only an authenticated orchestrator can reach.
    """
    run_request = convert_a2a_request_to_agent_run_request(request, part_converter)
    claimed = (_compat.meta_to_dict(request.metadata) or {}).get(USER_ID_KEY)
    if claimed:
        run_request.user_id = str(claimed)
    return run_request


def build_role_agent(role: str) -> BaseAgent:
    # Imported here so that a role does not load the other roles' code.
    if role == "policy_agent":
        from expense import policy_agent

        return policy_agent.build_agent()
    if role == "status_agent":
        from expense import status_agent

        return status_agent.build_agent()
    if role == "orchestrator":
        from expense import orchestrator, policy_agent, status_agent

        if orchestration_mode() == "remote":
            specialists: list[BaseAgent] = [
                remote_specialist(policy_agent.NAME),
                remote_specialist(status_agent.NAME),
            ]
        else:
            specialists = orchestrator.build_specialists_in_process()
        return orchestrator.build_agent(specialists)
    raise ValueError(f"AGENT_ROLE must be one of {ROLES}: {role}")


def build_a2a_app(role: str, host: str, port: int) -> Starlette:
    from google.adk.a2a.executor.a2a_agent_executor import A2aAgentExecutor
    from google.adk.a2a.executor.config import A2aAgentExecutorConfig
    from google.adk.a2a.utils.agent_to_a2a import to_a2a
    from google.adk.runners import Runner

    from .state import build_memory_service, build_session_service, build_task_store

    agent = build_role_agent(role)
    runner = Runner(
        app_name=role,
        agent=agent,
        session_service=build_session_service(),
        memory_service=build_memory_service(),
    )
    factory = None
    if os.environ.get(TRUST_CALLER_USER_ID_ENV, "").lower() == "true":

        def factory(r: Runner) -> A2aAgentExecutor:
            config = A2aAgentExecutorConfig(request_converter=trusting_request_converter)
            return A2aAgentExecutor(runner=r, config=config)

    app = to_a2a(
        agent,
        host=host,
        port=port,
        runner=runner,
        task_store=build_task_store(),
        agent_executor_factory=factory,
    )
    app.add_middleware(BaseHTTPMiddleware, dispatch=_inject_a2a_server_fault)
    if os.environ.get(ACCEPTED_TOKENS_FILE_ENV):
        app.add_middleware(BaseHTTPMiddleware, dispatch=_require_token)
    if os.environ.get(DEBUG_ROUTES_ENV, "").lower() == "true":
        app.add_route("/_debug/session", _session_debug_route(role, runner), methods=["GET"])
    return app


DEBUG_ROUTES_ENV = "EXPENSE_DEBUG_ROUTES"


def _session_debug_route(role: str, runner: Any) -> Any:
    """Lab only: report how many events a session holds, to observe what a restart kept."""

    async def route(request: Request) -> Any:
        from starlette.responses import JSONResponse

        session = await runner.session_service.get_session(
            app_name=role,
            user_id=request.query_params["user_id"],
            session_id=request.query_params["session_id"],
        )
        return JSONResponse(
            {"found": session is not None, "events": len(session.events or []) if session else 0}
        )

    return route


async def _inject_a2a_server_fault(request: Request, call_next: Any) -> Any:
    """Fault point `a2a_server`: delay or fail A2A calls, not the agent card fetch."""
    if request.method == "POST":
        try:
            await faults.ainject(faults.POINT_A2A_SERVER)
        except faults.InjectedFault as exc:
            return PlainTextResponse(str(exc), status_code=503)
    return await call_next(request)
