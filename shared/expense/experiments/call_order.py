"""T-21O: in which order does a cold orchestrator call its two specialists?

    uv run python -m experiments.call_order run [--cycles 2] [--wait 1000]

Runtimes must be created with RUNTIME_TRACE_CALLS=true. The trace lines are then read from
Cloud Logging and matched to each call by time. Results go to results/ (not tracked).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

from expense.common.a2a_support import GoogleBearerAuth

from .runtime_measure import endpoints, save, send
from .usecases import USE_CASES

GCLOUD = os.environ.get("GCLOUD", str(Path.home() / "google-cloud-sdk/bin/gcloud"))


def call(url: str, auth: GoogleBearerAuth, label: str) -> dict:
    uc = next(u for u in USE_CASES if u.id == "UC-3")
    started = time.time()
    r = send(url, uc.question, uc.user_id, auth)
    ok = r.get("http") == 200 and all(f in r.get("text", "") for f in uc.expect)
    row = {"label": label, "start": started, "end": time.time(), "seconds": r["seconds"]}
    row |= {"http": r.get("http"), "state": r.get("state"), "answered": ok}
    print(row, flush=True)
    return row


def read_logs(since: float) -> list[dict]:
    """The trace lines of all runtimes since `since` (epoch seconds), oldest first."""
    stamp = datetime.fromtimestamp(since - 60, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    query = (
        'resource.type="aiplatform.googleapis.com/ReasoningEngine" AND '
        f'"trace_calls" AND timestamp>="{stamp}"'
    )
    out = subprocess.run(
        [GCLOUD, "logging", "read", query, "--format=json", "--limit=2000"]
        + [f"--project={os.environ['GOOGLE_CLOUD_PROJECT']}"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    events = []
    for entry in json.loads(out or "[]"):
        payload = entry.get("jsonPayload") or entry.get("textPayload")
        if isinstance(payload, str) and payload.startswith("{"):
            payload = json.loads(payload)
        if isinstance(payload, dict) and "trace_calls" in payload:
            events.append(payload)
    return sorted(events, key=lambda e: e["t"])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("what", choices=["run"])
    parser.add_argument("--cycles", type=int, default=2)
    parser.add_argument("--wait", type=float, default=1000.0)
    args = parser.parse_args()
    auth = GoogleBearerAuth()
    url = endpoints()["orchestrator"]
    began, rows = time.time(), []
    for cycle in range(args.cycles):
        print(f"cycle {cycle}: idle {args.wait:.0f}s", flush=True)
        time.sleep(args.wait)
        rows.append({"cycle": cycle, **call(url, auth, "chain_cold")})
        time.sleep(13)
        rows.append({"cycle": cycle, **call(url, auth, "chain_warm")})
        save("call-order-partial", {"rows": rows})
    time.sleep(90)  # log ingestion
    print(save("call-order", {"wait": args.wait, "rows": rows, "events": read_logs(began)}))


if __name__ == "__main__":
    main()
