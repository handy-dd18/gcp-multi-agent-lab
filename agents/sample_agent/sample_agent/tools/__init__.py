"""Tool registry.

Add new tools here. Function tools go into `builtin.py` (or a new module),
remote tools (MCP etc.) are built from settings so they can be switched on
per environment without code changes.
"""

from __future__ import annotations

from ..config import AgentSettings
from .builtin import BUILTIN_TOOLS
from .mcp import build_mcp_toolsets


def build_tools(settings: AgentSettings) -> list:
    """Return all tools/toolsets enabled for the given settings."""
    return [*BUILTIN_TOOLS, *build_mcp_toolsets(settings.mcp_servers)]


__all__ = ["build_tools"]
