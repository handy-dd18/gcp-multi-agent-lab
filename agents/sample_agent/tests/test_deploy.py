import pytest

from deploy.cli import SOURCE_PACKAGES, build_config
from deploy.settings import DeploySettings

BASE = {"GOOGLE_CLOUD_PROJECT": "p"}


def test_cost_minimised_defaults():
    s = DeploySettings.from_env(BASE)
    cfg = build_config(s, "source")
    assert cfg["min_instances"] == 0
    assert cfg["max_instances"] == 1
    assert cfg["resource_limits"] == {"cpu": "1", "memory": "2Gi"}
    assert cfg["image_spec"] == {}
    assert cfg["source_packages"] == list(SOURCE_PACKAGES)
    assert "container_spec" not in cfg
    assert cfg["env_vars"]["GOOGLE_GENAI_USE_VERTEXAI"] == "TRUE"


def test_image_mode_requires_uri():
    with pytest.raises(SystemExit):
        build_config(DeploySettings.from_env(BASE), "image")
    cfg = build_config(DeploySettings.from_env({**BASE, "IMAGE_URI": "r/i:t"}), "image")
    assert cfg["container_spec"] == {"image_uri": "r/i:t"}
    assert "image_spec" not in cfg


def test_mcp_secret_injected_as_secret_ref():
    cfg = build_config(DeploySettings.from_env({**BASE, "MCP_SERVERS_SECRET": "mcp"}), "source")
    assert cfg["env_vars"]["MCP_SERVERS_JSON"] == {"secret": "mcp", "version": "latest"}


@pytest.mark.parametrize(
    "env",
    [
        {},
        {**BASE, "RUNTIME_CPU": "3"},
        {**BASE, "RUNTIME_MAX_INSTANCES": "one"},
        {**BASE, "RUNTIME_MIN_INSTANCES": "2", "RUNTIME_MAX_INSTANCES": "1"},
    ],
)
def test_invalid_settings(env):
    with pytest.raises(SystemExit):
        DeploySettings.from_env(env)


def test_runtime_enable_telemetry_sets_the_documented_variable():
    from deploy.settings import TELEMETRY_ENV_VAR, DeploySettings

    base = {"GOOGLE_CLOUD_PROJECT": "p"}
    assert TELEMETRY_ENV_VAR not in DeploySettings.from_env(base).env_vars
    on = DeploySettings.from_env({**base, "RUNTIME_ENABLE_TELEMETRY": "true"})
    assert on.env_vars[TELEMETRY_ENV_VAR] == "true"
