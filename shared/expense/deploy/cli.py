"""Deploy the three roles as managed A2aAgents on Agent Runtime (T-19, ADR-0011).

    uv run python -m deploy.cli plan   [--role R]   # print the create config; touches nothing
    uv run python -m deploy.cli create --role R     # create one role (asks first)
    uv run python -m deploy.cli list                # runtimes whose display_name has the prefix
    uv run python -m deploy.cli delete [--role R]   # delete them (asks first)

Environment: GOOGLE_CLOUD_PROJECT (never printed or committed), AGENT_RUNTIME_LOCATION
(default us-central1), AGENT_DISPLAY_NAME (prefix, default sample-agent-a02), STAGING_BUCKET.
The orchestrator needs the specialists' runtime resource names: they are looked up by name.
"""

from __future__ import annotations

import argparse
import os
import sys
from typing import Any

ROLES = ("policy_agent", "status_agent", "orchestrator")
SPECIALISTS = ("policy_agent", "status_agent")
REQUIREMENTS = [
    "google-cloud-aiplatform[agent_engines]==2.11.0",
    "google-adk[a2a,db]==2.15.1",
    "a2a-sdk==1.4.0",
    "aiosqlite",
    "pyyaml",
]
RESOURCE_LIMITS = {"cpu": "1", "memory": "2Gi"}  # ADR-0004
LABELS = {"lab-article": "02", "lab-purpose": "a2a-runtime"}


def prefix() -> str:
    return os.environ.get("AGENT_DISPLAY_NAME", "sample-agent-a02")


def display_name(role: str) -> str:
    return f"{prefix()}-{role.replace('_', '-')}"


def location() -> str:
    return os.environ.get("AGENT_RUNTIME_LOCATION", "us-central1")


def a2a_url(resource_name: str) -> str:
    return f"https://{location()}-aiplatform.googleapis.com/v1beta1/{resource_name}/a2a"


def role_env(role: str, specialist_urls: dict[str, str] | None = None) -> dict[str, str]:
    """Environment of the runtime. The stub model keeps model cost at zero (real: T-17)."""
    env = {
        "MODEL_BACKEND": "stub",
        "TASK_STORE": "memory",
        "SESSION_BACKEND": "memory",
        "MEMORY_BACKEND": "memory",
    }
    # U-9: the orchestrator is the entry point, so it must take the caller's user_id too;
    # otherwise it forwards A2A_USER_<context> to the specialists. Callers are IAM-authenticated.
    env["TRUST_CALLER_USER_ID"] = "true"
    if fault_json := os.environ.get("RUNTIME_FAULT_JSON"):  # experiments only
        env["FAULT_JSON"] = fault_json
    if trace := os.environ.get("RUNTIME_TRACE_CALLS"):  # experiments only (T-21O)
        env["TRACE_CALLS"] = trace
    if role == "orchestrator":
        env |= {"ORCHESTRATION_MODE": "remote", "A2A_AUTH": "google"}
        env |= {
            "POLICY_AGENT_URL": (specialist_urls or {}).get("policy_agent", "<policy_agent url>"),
            "STATUS_AGENT_URL": (specialist_urls or {}).get("status_agent", "<status_agent url>"),
        }
    return env


def create_config(role: str, specialist_urls: dict[str, str] | None = None) -> dict[str, Any]:
    bucket = os.environ.get("STAGING_BUCKET", "")
    config: dict[str, Any] = {
        "display_name": display_name(role),
        "description": f"expense {role} (managed A2aAgent)",
        "requirements": REQUIREMENTS,
        "extra_packages": ["expense"],
        "env_vars": role_env(role, specialist_urls),
        "min_instances": 0,
        "max_instances": 1,
        "resource_limits": RESOURCE_LIMITS,
        "container_concurrency": 3,
        "labels": LABELS,
        "staging_bucket": (bucket if bucket.startswith("gs://") or not bucket else f"gs://{bucket}")
        or "<STAGING_BUCKET is not set>",
    }
    if sa := os.environ.get("RUNTIME_SERVICE_ACCOUNT"):
        config["service_account"] = sa
    return config


def _client() -> Any:
    import agentplatform

    project = os.environ.get("GOOGLE_CLOUD_PROJECT", "").strip()
    if not project:
        raise SystemExit("GOOGLE_CLOUD_PROJECT is required")
    return agentplatform.Client(
        project=project, location=location(), http_options={"api_version": "v1beta1"}
    )


def _mine(client: Any) -> list[Any]:
    return [
        r
        for r in client.runtimes.list()
        if (r.api_resource.display_name or "").startswith(prefix())
    ]


def cmd_plan(args: argparse.Namespace) -> None:
    import json

    for role in [args.role] if args.role else ROLES:
        print(f"## {role}")
        print(json.dumps(create_config(role), indent=2, ensure_ascii=False))


def _confirm(question: str, yes: bool) -> bool:
    return yes or input(f"{question} [y/N] ").strip().lower() == "y"


def cmd_create(args: argparse.Namespace) -> None:
    from expense.common.runtime_a2a import runtime_a2a_agent

    client = _client()
    urls = {
        role: a2a_url(r.api_resource.name)
        for r in _mine(client)
        for role in SPECIALISTS
        if r.api_resource.display_name == display_name(role)
    }
    if args.role == "orchestrator" and set(urls) != set(SPECIALISTS):
        raise SystemExit("deploy policy_agent and status_agent first")
    config = create_config(args.role, urls)
    if "<" in config["staging_bucket"]:
        raise SystemExit("set STAGING_BUCKET")
    if not _confirm(f"Create {config['display_name']} ({location()})?", args.yes):
        print("Aborted")
        return
    runtime = client.runtimes.create(agent=runtime_a2a_agent(args.role), config=config)
    print(f"RESOURCE_NAME={runtime.api_resource.name}")


def cmd_list(_args: argparse.Namespace) -> None:
    for r in _mine(_client()):
        print(f"{r.api_resource.name}\t{r.api_resource.display_name}")


def cmd_delete(args: argparse.Namespace) -> None:
    client = _client()
    targets = [
        r
        for r in _mine(client)
        if not args.role or r.api_resource.display_name == display_name(args.role)
    ]
    for r in targets:
        name = r.api_resource.name
        if _confirm(f"Delete {name}?", args.yes):
            client.runtimes.delete(name=name, force=True)
            print(f"Deleted {name}")
    if not targets:
        print("nothing to delete")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="deploy.cli", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name, func in (("plan", cmd_plan), ("create", cmd_create), ("delete", cmd_delete)):
        p = sub.add_parser(name)
        p.add_argument("--role", choices=ROLES, required=name == "create")
        if name != "plan":
            p.add_argument("-y", "--yes", action="store_true")
        p.set_defaults(func=func)
    sub.add_parser("list").set_defaults(func=cmd_list)
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main(sys.argv[1:])
