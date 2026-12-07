"""Deploy the spec 003 agent (one `AdkApp`, specialists in process) to Agent Runtime.

    uv run python -m deploy.team create | delete | list

Environment: GOOGLE_CLOUD_PROJECT, STAGING_BUCKET, RUNTIME_SERVICE_ACCOUNT.
"""

from __future__ import annotations

import os
import sys

from .cli import REQUIREMENTS, RESOURCE_LIMITS, _client

DISPLAY_NAME = "lab-a06-agent"


def _mine(client):
    return [r for r in client.runtimes.list() if r.api_resource.display_name == DISPLAY_NAME]


def create() -> None:
    os.environ["MODEL_BACKEND"] = "gemini"  # the model object is built here and pickled
    from vertexai.agent_engines import AdkApp

    from expense.team.agent import build_agent

    runtime = _client().runtimes.create(
        agent=AdkApp(agent=build_agent()),
        config={
            "display_name": DISPLAY_NAME,
            "requirements": REQUIREMENTS,
            "extra_packages": ["expense"],
            "env_vars": {"MODEL_BACKEND": "gemini"},
            "min_instances": 0,
            "max_instances": 1,
            "resource_limits": RESOURCE_LIMITS,
            "container_concurrency": 3,
            "labels": {"lab-article": "06"},
            "staging_bucket": f"gs://{os.environ['STAGING_BUCKET']}",
            "service_account": os.environ["RUNTIME_SERVICE_ACCOUNT"],
        },
    )
    print(runtime.api_resource.name)


def main(command: str) -> None:
    if command == "create":
        return create()
    client = _client()
    for r in _mine(client):
        if command == "delete":
            client.runtimes.delete(name=r.api_resource.name, force=True)
        print(command, r.api_resource.name)


if __name__ == "__main__":
    main(sys.argv[1])
