"""Factory for the ADK application wrapped by the container server."""

from __future__ import annotations

from agentplatform.frameworks.adk import AdkApp

from sample_agent.agent import build_agent
from sample_agent.config import AgentSettings


def build_adk_app(settings: AgentSettings | None = None) -> AdkApp:
    """Build the AdkApp used to serve the Agent Runtime class methods.

    SESSION_BACKEND:
      memory  -> in-process sessions/memory. No extra cost, but state is lost
                 whenever the instance scales to zero or restarts.
      managed -> AdkApp defaults: Agent Platform Sessions / Memory Bank when the
                 runtime exposes GOOGLE_CLOUD_AGENT_ENGINE_ID, in-memory otherwise.
                 Sessions / Memory Bank are billed separately.
    """
    settings = settings or AgentSettings.from_env()
    kwargs: dict = {}
    if settings.session_backend == "memory":
        from google.adk.memory import InMemoryMemoryService
        from google.adk.sessions import InMemorySessionService

        kwargs["session_service_builder"] = InMemorySessionService
        kwargs["memory_service_builder"] = InMemoryMemoryService

    return AdkApp(agent=build_agent(settings), **kwargs)
