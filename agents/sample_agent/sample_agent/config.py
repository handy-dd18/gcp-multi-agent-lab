"""Runtime settings for the agent, resolved from environment variables.

All knobs that differ between local / Agent Runtime / future integrations
(MCP, Gemini Enterprise) are funnelled through this module so that the agent
definition itself stays environment-agnostic.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field

DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_MODEL_LOCATION = "global"
DEFAULT_AGENT_NAME = "sample_agent"
SESSION_BACKENDS = ("memory", "managed")
MEMORY_BACKENDS = ("none", "memory_bank")


class ConfigError(ValueError):
    """Raised when an environment variable has an invalid value."""


@dataclass(frozen=True)
class McpServerConfig:
    """Connection settings for a remote MCP server (Streamable HTTP)."""

    name: str
    url: str
    headers: dict[str, str] = field(default_factory=dict)
    tool_filter: tuple[str, ...] | None = None
    timeout_seconds: float = 30.0

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> McpServerConfig:
        try:
            name = str(raw["name"])
            url = str(raw["url"])
        except KeyError as e:
            raise ConfigError(f"MCP server entry is missing required key: {e}") from e
        if not url.startswith(("https://", "http://")):
            raise ConfigError(f"MCP server '{name}' url must be http(s): {url}")
        headers = raw.get("headers") or {}
        if not isinstance(headers, Mapping):
            raise ConfigError(f"MCP server '{name}' headers must be an object")
        tool_filter = raw.get("tool_filter")
        if tool_filter is not None and not isinstance(tool_filter, list):
            raise ConfigError(f"MCP server '{name}' tool_filter must be a list")
        try:
            timeout_seconds = float(raw.get("timeout_seconds", 30.0))
        except (TypeError, ValueError) as e:
            raise ConfigError(f"MCP server '{name}' timeout_seconds must be a number") from e
        if timeout_seconds <= 0:
            raise ConfigError(f"MCP server '{name}' timeout_seconds must be positive")
        return cls(
            name=name,
            url=url,
            headers={str(k): str(v) for k, v in headers.items()},
            tool_filter=tuple(str(t) for t in tool_filter) if tool_filter else None,
            timeout_seconds=timeout_seconds,
        )


@dataclass(frozen=True)
class AgentSettings:
    """Settings that shape the agent and its tools."""

    agent_name: str = DEFAULT_AGENT_NAME
    model: str = DEFAULT_MODEL
    model_location: str = DEFAULT_MODEL_LOCATION
    session_backend: str = "memory"
    memory_backend: str = "none"
    mcp_servers: tuple[McpServerConfig, ...] = ()

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> AgentSettings:
        env = os.environ if env is None else env

        session_backend = env.get("SESSION_BACKEND", "memory").strip().lower()
        if session_backend not in SESSION_BACKENDS:
            raise ConfigError(
                f"SESSION_BACKEND must be one of {SESSION_BACKENDS}, got '{session_backend}'"
            )

        memory_backend = env.get("MEMORY_BACKEND", "none").strip().lower()
        if memory_backend not in MEMORY_BACKENDS:
            raise ConfigError(
                f"MEMORY_BACKEND must be one of {MEMORY_BACKENDS}, got '{memory_backend}'"
            )
        if memory_backend == "memory_bank" and session_backend != "managed":
            raise ConfigError("MEMORY_BACKEND=memory_bank requires SESSION_BACKEND=managed")

        return cls(
            agent_name=env.get("AGENT_NAME", DEFAULT_AGENT_NAME),
            model=env.get("MODEL", DEFAULT_MODEL),
            model_location=env.get("MODEL_LOCATION", DEFAULT_MODEL_LOCATION),
            session_backend=session_backend,
            memory_backend=memory_backend,
            mcp_servers=_parse_mcp_servers(env.get("MCP_SERVERS_JSON", "")),
        )


def _parse_mcp_servers(raw: str) -> tuple[McpServerConfig, ...]:
    raw = raw.strip()
    if not raw:
        return ()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ConfigError(f"MCP_SERVERS_JSON is not valid JSON: {e}") from e
    if not isinstance(data, list):
        raise ConfigError("MCP_SERVERS_JSON must be a JSON array")
    if not all(isinstance(item, Mapping) for item in data):
        raise ConfigError("MCP_SERVERS_JSON entries must be JSON objects")
    servers = tuple(McpServerConfig.from_dict(item) for item in data)
    names = [s.name for s in servers]
    if len(names) != len(set(names)):
        raise ConfigError("MCP server names must be unique")
    return servers
