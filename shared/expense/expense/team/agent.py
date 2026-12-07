"""The orchestrator with the specialist gate (spec 003, U-2: checked at call time)."""

from __future__ import annotations

from typing import Any

from google.adk.agents import Agent
from google.adk.tools import BaseTool, ToolContext

from expense import orchestrator
from expense.status_agent.agent import ACTOR_KEY

from .authz import SPECIALISTS

ALLOWED_KEY = "temp:allowed_agents"


def state_delta(actor_id: str, allowed: list[str]) -> dict[str, Any]:
    """What the relay passes with one message. Both come from the verified token and the
    directory, never from the request body or the model."""
    return {ACTOR_KEY: actor_id, ALLOWED_KEY: list(allowed)}


def gate_specialists(
    tool: BaseTool, args: dict[str, Any], tool_context: ToolContext
) -> dict[str, Any] | None:
    """Refuse a specialist that this invocation may not use. Nothing passed means nothing
    allowed."""
    if tool.name not in SPECIALISTS or tool.name in tool_context.state.get(ALLOWED_KEY, []):
        return None
    return {"error": f"この会話では {tool.name} を使えません。"}


def build_agent() -> Agent:
    return orchestrator.build_agent(before_tool_callback=gate_specialists)
