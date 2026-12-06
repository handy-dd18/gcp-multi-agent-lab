"""Entry point of one role: `AGENT_ROLE=policy_agent PORT=8101 python -m server.main`."""

from __future__ import annotations

import os

import uvicorn

from expense.common.a2a_support import ROLES, build_a2a_app
from expense.common.tracing import instrument_server, setup_tracing

DEFAULT_PORTS = {"policy_agent": 8101, "status_agent": 8102, "orchestrator": 8100}


def main() -> None:
    role = os.environ.get("AGENT_ROLE", "")
    if role not in ROLES:
        raise SystemExit(f"AGENT_ROLE must be one of {ROLES}")
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", DEFAULT_PORTS[role]))
    setup_tracing(role)
    app = build_a2a_app(role, host, port)
    instrument_server(app)
    uvicorn.run(
        app,
        host=host,
        port=port,
        log_level=os.environ.get("LOG_LEVEL", "warning"),
    )


if __name__ == "__main__":
    main()
