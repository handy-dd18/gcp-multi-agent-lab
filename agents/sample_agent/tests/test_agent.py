from google.adk.tools.mcp_tool.mcp_toolset import McpToolset
from google.adk.tools.preload_memory_tool import PreloadMemoryTool

from sample_agent.agent import build_agent, root_agent
from sample_agent.config import AgentSettings, McpServerConfig
from sample_agent.tools.builtin import get_current_time


def test_root_agent_defined():
    assert root_agent.name == "sample_agent"
    assert root_agent.model.model == "gemini-3.5-flash-lite"
    assert root_agent.model.client_kwargs == {"enterprise": True, "location": "global"}


def test_get_current_time():
    assert get_current_time("UTC")["status"] == "success"
    assert get_current_time("Not/AZone")["status"] == "error"


def test_mcp_toolset_added_when_configured():
    settings = AgentSettings(
        mcp_servers=(McpServerConfig(name="docs", url="https://example.com/mcp"),)
    )
    agent = build_agent(settings)
    assert any(isinstance(t, McpToolset) for t in agent.tools)
    assert get_current_time in agent.tools


def test_memory_tool_added_only_for_memory_bank():
    def has_memory_tool(settings):
        return any(isinstance(t, PreloadMemoryTool) for t in build_agent(settings).tools)

    assert not has_memory_tool(AgentSettings())
    assert has_memory_tool(AgentSettings(session_backend="managed", memory_backend="memory_bank"))
