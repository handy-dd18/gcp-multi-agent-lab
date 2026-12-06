"""Article 4 (T-22d): call the three managed A2aAgents of article 4 on Agent Runtime.

    uv run python -m experiments.a04_runtime uc [--repeat N] [--pace SECONDS] [--label L]
    uv run python -m experiments.a04_runtime traces --since 2026-12-06T13:00:00Z

Needs GOOGLE_CLOUD_PROJECT. The runtimes (display name starts with A04_PREFIX, default
lab-a04) are deployed by article 2's `deploy.cli` (commit a536b09); see the runbook. Results go to
articles/04-permissions-tracing/results/ (not tracked) as JSON lines. The A2A request quota
is 10 per minute per project and region, so keep --pace at 15 seconds or more.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import google.auth
import httpx
from google.auth.transport.requests import AuthorizedSession

RESULTS = Path(__file__).resolve().parents[3] / "articles" / "04-permissions-tracing" / "results"
SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]
USE_CASES = (
    ("UC-1", "宿泊費の上限を教えて", ("POL-002",)),
    ("UC-2", "APP-0001 の状況は？", ("承認待ち",)),
    ("UC-3", "交通費の規程と、私の申請の状況を教えて", ("POL-001", "APP-0001")),
)
FAILURE_MARKERS = ("403", "failed", "PERMISSION_DENIED")


def prefix() -> str:
    return os.environ.get("A04_PREFIX", "lab-a04")


def location() -> str:
    return os.environ.get("AGENT_RUNTIME_LOCATION", "us-central1")


def session() -> AuthorizedSession:
    creds, _ = google.auth.default(scopes=SCOPES)
    return AuthorizedSession(creds)


def endpoints(s: AuthorizedSession) -> dict[str, str]:
    """role -> A2A base URL, found by display name."""
    project = os.environ["GOOGLE_CLOUD_PROJECT"]
    loc = location()
    base = f"https://{loc}-aiplatform.googleapis.com/v1beta1/projects/{project}/locations/{loc}"
    reply = s.get(f"{base}/reasoningEngines", params={"pageSize": 100})
    reply.raise_for_status()
    found = {}
    for e in reply.json().get("reasoningEngines", []):
        name = e.get("displayName", "")
        for role in ("policy_agent", "status_agent", "orchestrator"):
            if name == f"{prefix()}-{role.replace('_', '-')}":
                found[role] = f"https://{loc}-aiplatform.googleapis.com/v1beta1/{e['name']}/a2a"
    return found


def send(s: AuthorizedSession, url: str, text: str, user_id: str = "user-a") -> dict:
    body = {
        "message": {
            "messageId": f"m-{time.time_ns()}",
            "role": "ROLE_USER",
            "parts": [{"text": text}],
        },
        "metadata": {"user_id": user_id},
    }
    started = time.monotonic()
    try:
        reply = s.post(
            url + "/message:send", json=body, headers={"A2A-Version": "1.0"}, timeout=180
        )
        seconds = round(time.monotonic() - started, 2)
        data = (
            reply.json()
            if reply.headers.get("content-type", "").startswith("application/json")
            else {}
        )
        task = data.get("task") or {}
        return {
            "http": reply.status_code,
            "seconds": seconds,
            "state": (task.get("status") or {}).get("state"),
            "text": json.dumps(data, ensure_ascii=False) if data else reply.text[:500],
        }
    except (httpx.HTTPError, OSError) as exc:
        return {"http": None, "seconds": round(time.monotonic() - started, 2), "error": repr(exc)}


def jst() -> str:
    return datetime.now(timezone(timedelta(hours=9))).strftime("%H:%M:%S")


def run_uc(repeat: int, pace: float, label: str) -> None:
    s = session()
    urls = endpoints(s)
    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"a04_uc_{label}.jsonl"
    for i in range(repeat):
        for uc_id, question, expect in USE_CASES:
            r = send(s, urls["orchestrator"], question)
            text = r.get("text", "")
            row = {
                "label": label,
                "at_jst": jst(),
                "uc": uc_id,
                "i": i,
                "http": r.get("http"),
                "seconds": r["seconds"],
                "state": r.get("state"),
                "has_expected": r.get("http") == 200 and all(f in text for f in expect),
                "failure_text": any(m in text for m in FAILURE_MARKERS),
                "error": r.get("error"),
            }
            with out.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(row, flush=True)
            time.sleep(pace)


def run_traces(since: str) -> None:
    """List traces since a time. The API can return an empty page together with a next-page
    token, so every page is read."""
    s = session()
    project = os.environ["GOOGLE_CLOUD_PROJECT"]
    url = f"https://cloudtrace.googleapis.com/v1/projects/{project}/traces"
    params: dict[str, str | int] = {"startTime": since, "view": "COMPLETE", "pageSize": 100}
    traces: list[dict] = []
    pages = 0
    while True:
        reply = s.get(url, params=params, headers={"x-goog-user-project": project})
        reply.raise_for_status()
        body = reply.json()
        traces += body.get("traces", [])
        pages += 1
        token = body.get("nextPageToken")
        if not token or pages >= 50:
            break
        params["pageToken"] = token
    rows = []
    for t in traces:
        names = [sp["name"] for sp in t["spans"]]
        rows.append(
            {
                "trace": t["traceId"][:8],
                "spans": len(names),
                "resources": sorted(
                    {
                        sp["labels"]["cloud.resource_id"].rsplit("/", 1)[-1]
                        for sp in t["spans"]
                        if "cloud.resource_id" in sp.get("labels", {})
                    }
                ),
                "invoke_agent": sorted({n for n in names if n.startswith("invoke_agent")}),
                "roots": sum(1 for sp in t["spans"] if not sp.get("parentSpanId")),
            }
        )
    print(f"pages={pages} complete={not token}", file=sys.stderr)
    print(json.dumps(sorted(rows, key=lambda r: -r["spans"]), ensure_ascii=False, indent=1))


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    uc = sub.add_parser("uc")
    uc.add_argument("--repeat", type=int, default=1)
    uc.add_argument("--pace", type=float, default=15.0)
    uc.add_argument("--label", default="run")
    tr = sub.add_parser("traces")
    tr.add_argument("--since", required=True)
    args = ap.parse_args()
    if args.cmd == "uc":
        run_uc(args.repeat, args.pace, args.label)
    else:
        run_traces(args.since)


if __name__ == "__main__":
    main()
