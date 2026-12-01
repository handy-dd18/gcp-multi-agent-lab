import pytest


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch):
    for key in ("MCP_SERVERS_JSON", "SESSION_BACKEND", "MODEL", "MODEL_LOCATION", "AGENT_NAME"):
        monkeypatch.delenv(key, raising=False)
