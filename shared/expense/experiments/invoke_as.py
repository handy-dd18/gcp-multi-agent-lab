"""T-22 (cloud): call a deployed Agent Runtime as another service account.

    uv run python -m experiments.invoke_as --engine RESOURCE_NAME --sa SA_EMAIL "質問" [--dry-run]

The caller's own credentials must hold roles/iam.serviceAccountTokenCreator on --sa.
The request shape (`:streamQuery`, class_method, input) is NOT verified against a
deployed engine yet; the first baseline call in the runbook checks it. Prints the HTTP
status and the error body, because the failure shape is what T-22 measures.
"""

from __future__ import annotations

import argparse
import json
import sys

SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]


def build_request(engine: str, message: str, user_id: str = "user-a") -> tuple[str, dict]:
    """engine: projects/P/locations/L/reasoningEngines/ID."""
    location = engine.split("/")[3]
    url = f"https://{location}-aiplatform.googleapis.com/v1/{engine}:streamQuery?alt=sse"
    body = {
        "class_method": "async_stream_query",
        "input": {"user_id": user_id, "message": message},
    }
    return url, body


def call(engine: str, sa: str, message: str) -> tuple[int, str]:
    import google.auth
    import httpx
    from google.auth.impersonated_credentials import Credentials
    from google.auth.transport.requests import Request

    source, _ = google.auth.default(scopes=SCOPES)
    creds = Credentials(source, target_principal=sa, target_scopes=SCOPES)
    creds.refresh(Request())
    url, body = build_request(engine, message)
    resp = httpx.post(
        url, json=body, headers={"Authorization": f"Bearer {creds.token}"}, timeout=120
    )
    return resp.status_code, resp.text


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", required=True)
    ap.add_argument("--sa", required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("message")
    args = ap.parse_args()
    if args.dry_run:
        url, body = build_request(args.engine, args.message)
        print(json.dumps({"url": url, "body": body}, ensure_ascii=False, indent=2))
        return 0
    status, text = call(args.engine, args.sa, args.message)
    print(json.dumps({"status": status, "body": text[:2000]}, ensure_ascii=False, indent=2))
    return 0 if status == 200 else 1


if __name__ == "__main__":
    sys.exit(main())
