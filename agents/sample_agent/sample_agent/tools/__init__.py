"""Tool registry.

Add new tools here. Function tools go into `builtin.py` (or a new module),
remote tools (MCP etc.) are built from settings so they can be switched on
per environment without code changes.
"""

from __future__ import annotations

from google.adk.tools.preload_memory_tool import PreloadMemoryTool

from ..config import AgentSettings
from .builtin import BUILTIN_TOOLS
from .mcp import build_mcp_toolsets


def build_tools(settings: AgentSettings) -> list:
    """Return all tools/toolsets enabled for the given settings."""
    tools = [*BUILTIN_TOOLS, *build_mcp_toolsets(settings.mcp_servers)]
    if settings.memory_backend == "memory_bank":
        # Searches memory with the user's message before each model call. Memories are
        # generated only when a client calls async_add_session_to_memory.
        tools.append(PreloadMemoryTool())
    return tools


__all__ = ["build_tools"]
