"""A2A publishing and calling helpers (REQ-ARC-02)."""

from __future__ import annotations

import os

from google.adk.agents import BaseAgent
from google.adk.agents.remote_a2a_agent import RemoteA2aAgent
from starlette.applications import Starlette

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


def remote_specialist(name: str, url: str | None = None) -> RemoteA2aAgent:
    """A client for a specialist published over A2A. Its name must equal the local agent's,
    so that the orchestrator's tool names do not depend on the mode."""
    base = url or specialist_url(name)
    return RemoteA2aAgent(name=name, agent_card=base + AGENT_CARD_PATH)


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
    return to_a2a(agent, host=host, port=port, runner=runner, task_store=build_task_store())
