import pytest

from sample_agent.config import AgentSettings, ConfigError


def test_defaults():
    s = AgentSettings.from_env({})
    assert s.model == "gemini-3.5-flash-lite"
    assert s.model_location == "global"
    assert s.session_backend == "memory"
    assert s.mcp_servers == ()


def test_mcp_servers_parsed():
    s = AgentSettings.from_env(
        {
            "MCP_SERVERS_JSON": '[{"name": "docs", "url": "https://example.com/mcp",'
            ' "headers": {"X-Key": "v"}, "tool_filter": ["search"]}]'
        }
    )
    (server,) = s.mcp_servers
    assert server.name == "docs"
    assert server.headers == {"X-Key": "v"}
    assert server.tool_filter == ("search",)


@pytest.mark.parametrize(
    "raw",
    [
        "not-json",
        '{"name": "x"}',
        '[{"name": "x"}]',
        '[{"name": "x", "url": "ftp://x"}]',
        '[{"name": "x", "url": "https://a"}, {"name": "x", "url": "https://b"}]',
        '[{"name": "x", "url": "https://a", "timeout_seconds": "abc"}]',
        '["https://a"]',
    ],
)
def test_invalid_mcp_servers(raw):
    with pytest.raises(ConfigError):
        AgentSettings.from_env({"MCP_SERVERS_JSON": raw})


def test_invalid_session_backend():
    with pytest.raises(ConfigError):
        AgentSettings.from_env({"SESSION_BACKEND": "redis"})


def test_memory_backend():
    assert AgentSettings.from_env({}).memory_backend == "none"
    s = AgentSettings.from_env({"SESSION_BACKEND": "managed", "MEMORY_BACKEND": "memory_bank"})
    assert s.memory_backend == "memory_bank"


@pytest.mark.parametrize(
    "env",
    [{"MEMORY_BACKEND": "redis"}, {"MEMORY_BACKEND": "memory_bank"}],
)
def test_invalid_memory_backend(env):
    with pytest.raises(ConfigError):
        AgentSettings.from_env(env)
