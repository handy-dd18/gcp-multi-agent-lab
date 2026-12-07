"""T-22e: which permissions do Sessions and Memory Bank calls need? Calls them as another SA.

    uv run python -m experiments.a04_state_perms --engine RESOURCE_NAME --sa SA_EMAIL --label L

Prints one JSON line per operation with the HTTP status and the denied permission, if any.
Operations that need an existing session use one created with the caller's own credentials,
so one missing permission does not hide the others.
"""

from __future__ import annotations

import argparse
import json
import re
import time

import google.auth
from google.auth.impersonated_credentials import Credentials
from google.auth.transport.requests import AuthorizedSession

SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]


def denied(text: str) -> str | None:
    m = re.search(r"Permission '([\w.]+)' denied", text)
    return m.group(1) if m else None


def wait(s: AuthorizedSession, host: str, op: dict) -> dict:
    """Poll a long-running operation with the owner credentials."""
    for _ in range(60):
        if op.get("done"):
            break
        time.sleep(2)
        op = s.get(f"{host}/{op['name']}").json()
    return op


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", required=True)
    ap.add_argument("--sa", required=True)
    ap.add_argument("--label", default="run")
    args = ap.parse_args()
    source, _ = google.auth.default(scopes=SCOPES)
    owner = AuthorizedSession(source)
    sa = AuthorizedSession(Credentials(source, target_principal=args.sa, target_scopes=SCOPES))
    location = args.engine.split("/")[3]
    host = f"https://{location}-aiplatform.googleapis.com/v1beta1"
    base = f"{host}/{args.engine}"
    made = wait(owner, host, owner.post(f"{base}/sessions", json={"userId": "user-a"}).json())
    session = f"{host}/{made['response']['name']}"
    event = {
        "author": "user",
        "invocationId": "i1",
        "timestamp": "2026-01-01T00:00:00Z",
        "content": {"role": "user", "parts": [{"text": "私の部署は経理部です"}]},
    }
    scope = {"user_id": "user-a"}
    ops = (
        ("create_session", "post", f"{base}/sessions", {"userId": "user-a"}),
        ("get_session", "get", session, None),
        ("list_sessions", "get", f"{base}/sessions", None),
        ("append_event", "post", f"{session}:appendEvent", event),
        ("list_events", "get", f"{session}/events", None),
        ("update_session", "patch", f"{session}?updateMask=displayName", {"displayName": "x"}),
        (
            "generate_memories",
            "post",
            f"{base}/memories:generate",
            {"directContentsSource": {"events": [{"content": event["content"]}]}, "scope": scope},
        ),
        (
            "retrieve_memories",
            "post",
            f"{base}/memories:retrieve",
            {"scope": scope, "similaritySearchParams": {"searchQuery": "部署"}},
        ),
    )
    for name, method, url, body in ops:
        reply = sa.request(method.upper(), url, json=body, timeout=120)
        operation_error = None
        if name == "generate_memories" and reply.ok:  # asynchronous: check how it ended
            done = wait(owner, host, reply.json())
            operation_error = done.get("error") or (None if done.get("done") else "not done")
        print(
            json.dumps(
                {
                    "label": args.label,
                    "op": name,
                    "http": reply.status_code,
                    "denied": denied(reply.text),
                    "operation_error": operation_error,
                    "error": None if reply.ok else reply.text[:200],
                }
            ),
            flush=True,
        )


if __name__ == "__main__":
    main()
