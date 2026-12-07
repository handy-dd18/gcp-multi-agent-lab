"""Deployment settings, read from environment variables (and `.env` if present)."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

# Env vars that Agent Runtime reserves and that must not be passed via env_vars.
RESERVED_ENV_VARS = frozenset(
    {
        "GOOGLE_CLOUD_PROJECT",
        "GOOGLE_CLOUD_QUOTA_PROJECT",
        "GOOGLE_CLOUD_LOCATION",
        "PORT",
        "K_SERVICE",
        "K_REVISION",
        "K_CONFIGURATION",
        "GOOGLE_APPLICATION_CREDENTIALS",
    }
)
RESERVED_ENV_PREFIX = "GOOGLE_CLOUD_AGENT_ENGINE"
# The one reserved-prefix variable that the documentation tells users to set at deploy time
# (traces, logs and metrics to Cloud Observability). Set it only through RUNTIME_ENABLE_TELEMETRY.
TELEMETRY_ENV_VAR = "GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY"

# Env vars forwarded from the deploy environment to the runtime container.
FORWARDED_ENV_VARS = (
    "AGENT_NAME",
    "MODEL",
    "MODEL_LOCATION",
    "SESSION_BACKEND",
    "MEMORY_BACKEND",
    "LOG_LEVEL",
)

CPU_CHOICES = ("1", "2", "4", "6", "8")


@dataclass(frozen=True)
class DeploySettings:
    project: str
    location: str
    display_name: str
    service_account: str | None
    min_instances: int
    max_instances: int
    cpu: str
    memory: str
    container_concurrency: int
    env_vars: dict[str, str]
    mcp_servers_secret: str | None
    image_uri: str | None
    labels: dict[str, str]

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> DeploySettings:
        env = os.environ if env is None else env
        project = env.get("GOOGLE_CLOUD_PROJECT", "").strip()
        if not project:
            raise SystemExit("GOOGLE_CLOUD_PROJECT is required (set it in .env)")

        cpu = env.get("RUNTIME_CPU", "1")
        if cpu not in CPU_CHOICES:
            raise SystemExit(f"RUNTIME_CPU must be one of {CPU_CHOICES}")
        min_instances = _int(env, "RUNTIME_MIN_INSTANCES", 0)
        max_instances = _int(env, "RUNTIME_MAX_INSTANCES", 1)
        if not 0 <= min_instances <= 75:
            raise SystemExit("RUNTIME_MIN_INSTANCES must be in [0, 75]")
        if not 1 <= max_instances <= 1000 or max_instances < min_instances:
            raise SystemExit("RUNTIME_MAX_INSTANCES must be in [1, 1000] and >= min")

        env_vars = {k: env[k] for k in FORWARDED_ENV_VARS if env.get(k)}
        env_vars["GOOGLE_GENAI_USE_VERTEXAI"] = "TRUE"
        _assert_not_reserved(env_vars)
        # Unset is not "off": the SDK adds the variable itself, so "false" has to be explicit.
        if (telemetry := env.get("RUNTIME_ENABLE_TELEMETRY", "").lower()) in ("true", "false"):
            env_vars[TELEMETRY_ENV_VAR] = telemetry

        return cls(
            project=project,
            location=env.get("AGENT_RUNTIME_LOCATION", "us-central1"),
            display_name=env.get("AGENT_DISPLAY_NAME", "sample-agent"),
            service_account=env.get("RUNTIME_SERVICE_ACCOUNT") or None,
            min_instances=min_instances,
            max_instances=max_instances,
            cpu=cpu,
            memory=env.get("RUNTIME_MEMORY", "2Gi"),
            container_concurrency=_int(env, "RUNTIME_CONTAINER_CONCURRENCY", 3),
            env_vars=env_vars,
            mcp_servers_secret=env.get("MCP_SERVERS_SECRET") or None,
            image_uri=env.get("IMAGE_URI") or None,
            labels={"app": "sample-agent", "env": env.get("ENV_NAME", "dev")},
        )


def _assert_not_reserved(env_vars: Mapping[str, str]) -> None:
    bad = [k for k in env_vars if k in RESERVED_ENV_VARS or k.startswith(RESERVED_ENV_PREFIX)]
    if bad:
        raise SystemExit(f"Reserved env vars cannot be set on Agent Runtime: {bad}")


def _int(env: Mapping[str, str], key: str, default: int) -> int:
    raw = env.get(key, "")
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        raise SystemExit(f"{key} must be an integer, got '{raw}'") from None
