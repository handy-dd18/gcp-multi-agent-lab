"""Agent definition.

`root_agent` is the entry point for `adk web`, `adk run` and the container
server (`server/main.py`). Build logic lives in `build_agent` so tests and
future multi-agent compositions can construct agents with explicit settings.
"""

from __future__ import annotations

from google.adk.agents import Agent
from google.adk.models import Gemini

from .config import AgentSettings
from .prompts import DESCRIPTION, INSTRUCTION
from .tools import build_tools


def build_model(settings: AgentSettings) -> Gemini:
    # The Gemini endpoint location is decoupled from the Agent Runtime region:
    # GOOGLE_CLOUD_LOCATION is reserved on Agent Runtime, and recent Gemini
    # models are served from the `global` endpoint.
    return Gemini(
        model=settings.model,
        client_kwargs={"enterprise": True, "location": settings.model_location},
    )


def build_agent(settings: AgentSettings | None = None) -> Agent:
    settings = settings or AgentSettings.from_env()
    return Agent(
        name=settings.agent_name,
        model=build_model(settings),
        description=DESCRIPTION,
        instruction=INSTRUCTION,
        tools=build_tools(settings),
    )


root_agent = build_agent()
