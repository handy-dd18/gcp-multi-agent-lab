"""Remote MCP server integration (extension point).

MCP servers are configured with the `MCP_SERVERS_JSON` environment variable,
e.g.::

    [{"name": "docs", "url": "https://example.com/mcp",
      "headers": {"Authorization": "Bearer ..."}, "tool_filter": ["search"]}]

Only Streamable HTTP transport is supported here, because stdio servers would
have to be bundled into the container image.
"""

from __future__ import annotations

from collections.abc import Sequence

from ..config import McpServerConfig


def build_mcp_toolsets(servers: Sequence[McpServerConfig]) -> list:
    if not servers:
        return []

    # Imported lazily so the base agent does not pay the import cost when MCP is unused.
    from google.adk.tools.mcp_tool.mcp_session_manager import StreamableHTTPConnectionParams
    from google.adk.tools.mcp_tool.mcp_toolset import McpToolset

    return [
        McpToolset(
            connection_params=StreamableHTTPConnectionParams(
                url=server.url,
                headers=server.headers or None,
                timeout=server.timeout_seconds,
            ),
            tool_filter=list(server.tool_filter) if server.tool_filter else None,
            tool_name_prefix=server.name,
        )
        for server in servers
    ]
