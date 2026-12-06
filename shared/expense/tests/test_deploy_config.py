from __future__ import annotations

from deploy import cli


def test_names_carry_the_article_prefix(monkeypatch):
    monkeypatch.delenv("AGENT_DISPLAY_NAME", raising=False)
    assert cli.display_name("policy_agent") == "sample-agent-a02-policy-agent"


def test_cost_minimised_settings_for_every_role():
    for role in cli.ROLES:
        config = cli.create_config(role)
        assert (config["min_instances"], config["max_instances"]) == (0, 1)
        assert config["resource_limits"] == {"cpu": "1", "memory": "2Gi"}
        assert config["env_vars"]["MODEL_BACKEND"] == "stub"


def test_every_role_trusts_the_caller_user_id():
    # The orchestrator too, or it forwards A2A_USER_<context> to the specialists (U-9).
    for role in cli.ROLES:
        assert cli.role_env(role)["TRUST_CALLER_USER_ID"] == "true"


def test_orchestrator_gets_the_specialist_urls_and_auth():
    urls = {"policy_agent": "https://p/a2a", "status_agent": "https://s/a2a"}
    env = cli.role_env("orchestrator", urls)
    assert (env["POLICY_AGENT_URL"], env["STATUS_AGENT_URL"]) == ("https://p/a2a", "https://s/a2a")
    assert env["A2A_AUTH"] == "google" and env["ORCHESTRATION_MODE"] == "remote"


def test_project_id_is_not_in_the_config(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "secret-project")
    assert "secret-project" not in str(cli.create_config("orchestrator"))
