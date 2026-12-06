"""T-22c: call a deployed Agent Runtime as the caller service account and record how a denied
call looks. Run it in each phase (granted, revoked, restored); it prints one line per call.

    CALLER_SA=<caller service account email> RUNTIME_RESOURCE_NAME=<RESOURCE_NAME from deploy> \\
    GOOGLE_CLOUD_PROJECT=<project> uv run python -m deploy.auth_denied_probe [--calls 3]

The identity is the caller service account, impersonated from the ADC of the person running this.
See also auth_denied_measure.py, which records the timing of a revoke and a restore.
"""

from __future__ import annotations

import argparse
import os
import time

import google.auth
from google.auth import impersonated_credentials

SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]


def caller_credentials(caller_sa: str):
    source, _ = google.auth.default(scopes=SCOPES)
    return impersonated_credentials.Credentials(
        source_credentials=source, target_principal=caller_sa, target_scopes=SCOPES, lifetime=3600
    )


def one_call(client, name: str, message: str) -> str:
    begin = time.monotonic()
    try:
        runtime = client.runtimes.get(name=name)
        text, events, first = "", 0, ""
        for event in runtime.stream_query(user_id="probe", message=message):
            events += 1
            if events == 1:
                first = repr(event)[:150]
            payload = event.get("output", event) if isinstance(event, dict) else {}
            content = payload.get("content")
            for part in (content or {}).get("parts", []):
                text += part.get("text", "")
        outcome = f"ok: events={events} text={text[:60]!r} first={first!r}"
    except Exception as exc:  # the form of the failure is what we record
        outcome = f"{type(exc).__name__}: {str(exc)[:160]!r}"
    return f"{time.monotonic() - begin:5.1f}s  {outcome}"


def main() -> None:
    import agentplatform

    parser = argparse.ArgumentParser()
    parser.add_argument("--calls", type=int, default=3)
    parser.add_argument("--message", default="こんにちは")
    args = parser.parse_args()
    client = agentplatform.Client(
        project=os.environ["GOOGLE_CLOUD_PROJECT"],
        location=os.environ.get("AGENT_RUNTIME_LOCATION", "us-central1"),
        credentials=caller_credentials(os.environ["CALLER_SA"]),
    )
    name = os.environ["RUNTIME_RESOURCE_NAME"]
    for _ in range(args.calls):
        print(time.strftime("%H:%M:%S"), one_call(client, name, args.message), flush=True)


if __name__ == "__main__":
    main()
