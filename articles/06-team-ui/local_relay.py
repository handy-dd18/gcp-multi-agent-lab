"""The relay on 127.0.0.1 in front of the deployed agent, for the memory checks only.

    AGENT_RESOURCE=... uv run python ../../articles/06-team-ui/local_relay.py   # in shared/expense

Memory is scoped by the conversation's `user_id`, so these checks need neither Identity Platform
nor Cloud Run: the token is just `token-<name>`. Never expose this server.
"""

from __future__ import annotations

import os
import sys

import uvicorn

sys.path.insert(0, os.getcwd())

from expense.common.a2a_support import GoogleBearerAuth  # noqa: E402
from expense.team.agent import state_delta  # noqa: E402
from expense.team.authz import Principal, StaticDirectory  # noqa: E402
from expense.team.backend import RuntimeBackend  # noqa: E402
from web.app import create_app  # noqa: E402

PEOPLE = {
    n: Principal(f"emp-{n.lower()}", n, team, role)
    for n, team, role in (
        ("A", "sales", "member"),
        ("C", "sales", "manager"),
        ("D", "accounting", "member"),
        ("E", "accounting", "manager"),
    )
}


def verify(token: str) -> str:
    if not token.startswith("token-"):
        raise ValueError("not a local token")
    return token.removeprefix("token-")


if __name__ == "__main__":
    app = create_app(
        verify,
        StaticDirectory(PEOPLE),
        RuntimeBackend(os.environ["AGENT_RESOURCE"], GoogleBearerAuth()),
        state_delta,
    )
    uvicorn.run(app, host="127.0.0.1", port=8765)
