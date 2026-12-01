"""Deploy / operate the agent on Agent Runtime.

Usage (from agents/sample_agent, after `gcloud auth application-default login`):

    uv run python -m deploy.cli deploy               # Agent Runtime builds ./Dockerfile
    uv run python -m deploy.cli deploy --mode image  # pre-built image (IMAGE_URI)
    uv run python -m deploy.cli query "こんにちは"
    uv run python -m deploy.cli list
    uv run python -m deploy.cli delete

Authentication is ADC from the local gcloud login; no key files are used.
"""

from __future__ import annotations

import argparse
import logging
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from server.contract import CLASS_METHODS

from .settings import DeploySettings

AGENT_DIR = Path(__file__).resolve().parent.parent

# Files sent to Agent Runtime as the build context (paths relative to AGENT_DIR).
# The archive must stay under 8 MB; keep this list in sync with the Dockerfile.
SOURCE_PACKAGES = ("Dockerfile", "pyproject.toml", "uv.lock", "sample_agent", "server")

logger = logging.getLogger("deploy")


def _client(settings: DeploySettings):
    import agentplatform

    return agentplatform.Client(project=settings.project, location=settings.location)


def _find_existing(client, settings: DeploySettings):
    runtimes = list(
        client.runtimes.list(config={"filter": f'display_name="{settings.display_name}"'})
    )
    if len(runtimes) > 1:
        names = [r.api_resource.name for r in runtimes]
        raise SystemExit(f"Multiple runtimes share display_name: {names}")
    return runtimes[0] if runtimes else None


def build_config(settings: DeploySettings, mode: str) -> dict[str, Any]:
    env_vars: dict[str, Any] = dict(settings.env_vars)
    if settings.mcp_servers_secret:
        # MCP endpoints may carry credentials, so they are injected from Secret Manager.
        env_vars["MCP_SERVERS_JSON"] = {"secret": settings.mcp_servers_secret, "version": "latest"}

    config: dict[str, Any] = {
        "display_name": settings.display_name,
        "description": "ADK sample agent (custom container)",
        "agent_framework": "google-adk",
        "class_methods": [dict(m) for m in CLASS_METHODS],
        "env_vars": env_vars,
        "min_instances": settings.min_instances,
        "max_instances": settings.max_instances,
        "resource_limits": {"cpu": settings.cpu, "memory": settings.memory},
        "container_concurrency": settings.container_concurrency,
        "labels": settings.labels,
    }
    if settings.service_account:
        config["service_account"] = settings.service_account

    if mode == "source":
        _check_source_packages()
        config["source_packages"] = list(SOURCE_PACKAGES)
        config["image_spec"] = {}  # build the image from ./Dockerfile on Agent Runtime
    elif mode == "image":
        if not settings.image_uri:
            raise SystemExit("IMAGE_URI is required for --mode image")
        config["container_spec"] = {"image_uri": settings.image_uri}
    else:
        raise SystemExit(f"Unknown mode: {mode}")
    return config


def _check_source_packages() -> None:
    limit = 8 * 1024 * 1024
    total = 0
    for rel in SOURCE_PACKAGES:
        path = AGENT_DIR / rel
        if not path.exists():
            raise SystemExit(f"Missing source package: {path}")
        if path.is_dir():
            # The SDK archives directories verbatim; drop bytecode caches first.
            for cache in path.rglob("__pycache__"):
                shutil.rmtree(cache, ignore_errors=True)
        files = [path] if path.is_file() else [p for p in path.rglob("*") if p.is_file()]
        total += sum(p.stat().st_size for p in files)
    if total > limit:
        raise SystemExit(f"Source packages are {total} bytes; must be <= {limit}")


def cmd_deploy(args: argparse.Namespace, settings: DeploySettings) -> None:
    os.chdir(AGENT_DIR)  # source_packages are archived relative to the CWD
    config = build_config(settings, args.mode)
    if args.dry_run:
        import json

        shown = {k: v for k, v in config.items() if k != "source_packages"}
        shown["source_packages"] = config.get("source_packages")
        print(json.dumps(shown, indent=2, ensure_ascii=False))
        return

    client = _client(settings)
    existing = _find_existing(client, settings)
    if existing is None:
        logger.info("Creating runtime '%s' (%s mode)...", settings.display_name, args.mode)
        runtime = client.runtimes.create(config=config)
    else:
        name = existing.api_resource.name
        logger.info("Updating runtime %s (%s mode)...", name, args.mode)
        runtime = client.runtimes.update(name=name, config=config)
    print(f"RESOURCE_NAME={runtime.api_resource.name}")


def cmd_query(args: argparse.Namespace, settings: DeploySettings) -> None:
    client = _client(settings)
    existing = _find_existing(client, settings)
    if existing is None:
        raise SystemExit(f"Runtime '{settings.display_name}' not found")
    runtime = client.runtimes.get(name=existing.api_resource.name)

    kwargs: dict[str, Any] = {"user_id": args.user_id, "message": args.message}
    if args.session_id:
        kwargs["session_id"] = args.session_id
    for event in runtime.stream_query(**kwargs):
        content = event.get("content") if isinstance(event, dict) else None
        for part in (content or {}).get("parts", []):
            if part.get("text"):
                print(part["text"], end="", flush=True)
            elif part.get("function_call"):
                print(f"\n[tool call] {part['function_call'].get('name')}", file=sys.stderr)
        if args.verbose:
            print(f"\n[event] {event}", file=sys.stderr)
    print()


def cmd_list(_args: argparse.Namespace, settings: DeploySettings) -> None:
    client = _client(settings)
    for runtime in client.runtimes.list():
        r = runtime.api_resource
        print(f"{r.name}\t{r.display_name}\t{r.update_time}")


def cmd_delete(args: argparse.Namespace, settings: DeploySettings) -> None:
    client = _client(settings)
    existing = _find_existing(client, settings)
    if existing is None:
        print(f"Runtime '{settings.display_name}' not found; nothing to delete")
        return
    name = existing.api_resource.name
    if not args.yes and input(f"Delete {name}? [y/N] ").strip().lower() != "y":
        print("Aborted")
        return
    client.runtimes.delete(name=name, force=True)
    print(f"Deleted {name}")


def main(argv: list[str] | None = None) -> None:
    try:
        from dotenv import load_dotenv

        load_dotenv(AGENT_DIR / ".env")
    except ImportError:
        pass
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    parser = argparse.ArgumentParser(prog="deploy.cli", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("deploy", help="create or update the runtime")
    p.add_argument("--mode", choices=["source", "image"], default="source")
    p.add_argument("--dry-run", action="store_true", help="print the config without deploying")
    p.set_defaults(func=cmd_deploy)

    p = sub.add_parser("query", help="send a message via stream_query")
    p.add_argument("message")
    p.add_argument("--user-id", default="local-dev")
    p.add_argument("--session-id")
    p.add_argument("-v", "--verbose", action="store_true")
    p.set_defaults(func=cmd_query)

    p = sub.add_parser("list", help="list runtimes in the project/location")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("delete", help="delete the runtime (stops all billing for it)")
    p.add_argument("-y", "--yes", action="store_true")
    p.set_defaults(func=cmd_delete)

    args = parser.parse_args(argv)
    args.func(args, DeploySettings.from_env())


if __name__ == "__main__":
    main()
