"""T-19, T-21: call the three managed A2aAgents on Agent Runtime and time the calls.

    uv run python -m experiments.runtime_measure uc [--repeat N]   # UC-1..3 via the orchestrator
    uv run python -m experiments.runtime_measure chain [--repeat N] [--wait SECONDS]

Needs GOOGLE_CLOUD_PROJECT and the runtimes created by `deploy.cli` (found by display name).
Results go to articles/02-split-unit/results/ (not tracked).
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

from deploy import cli
from expense.common.a2a_support import GoogleBearerAuth

from .usecases import USE_CASES

RESULTS = Path(__file__).resolve().parents[3] / "articles" / "02-split-unit" / "results"


def endpoints() -> dict[str, str]:
    client = cli._client()
    found = {
        r.api_resource.display_name: cli.a2a_url(r.api_resource.name) for r in cli._mine(client)
    }
    return {
        role: found[cli.display_name(role)] for role in cli.ROLES if cli.display_name(role) in found
    }


def send(url: str, text: str, user_id: str, auth: GoogleBearerAuth, timeout: float = 180.0) -> dict:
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
        reply = httpx.post(
            url + "/message:send",
            json=body,
            headers={"A2A-Version": "1.0"},
            auth=auth,
            timeout=timeout,
        )
        seconds = round(time.monotonic() - started, 2)
        data = reply.json()
        task = data.get("task") or {}
        return {
            "http": reply.status_code,
            "seconds": seconds,
            "state": (task.get("status") or {}).get("state"),
            "text": json.dumps(data, ensure_ascii=False),
        }
    except httpx.HTTPError as exc:
        return {"http": None, "seconds": round(time.monotonic() - started, 2), "error": repr(exc)}


def run_uc(repeat: int, pace: float) -> list[dict]:
    auth = GoogleBearerAuth()
    urls = endpoints()
    rows = []
    for uc in USE_CASES:
        for i in range(repeat):
            r = send(urls["orchestrator"], uc.question, uc.user_id, auth)
            ok = r.get("http") == 200 and all(f in r.get("text", "") for f in uc.expect)
            rows.append(
                {
                    "uc": uc.id,
                    "i": i,
                    "http": r.get("http"),
                    "seconds": r["seconds"],
                    "state": r.get("state"),
                    "answered": ok,
                    "error": r.get("error"),
                }
            )
            print(rows[-1], flush=True)
            time.sleep(pace)  # A2A POST and stream quotas are 10 requests/min each (per region)
    return rows


def _jst() -> str:
    from datetime import timedelta, timezone

    return datetime.now(timezone(timedelta(hours=9))).strftime("%H:%M:%S")


def run_chain(pattern: str, wait: float) -> list[dict]:
    """After `wait` idle seconds (instances scale down after about 900 s), time the calls.

    X: UC-3 through the orchestrator (the chain starts cold), then UC-3 again (warm).
    Y: policy_agent, then status_agent directly (each cold), then UC-1 through the orchestrator
       (orchestrator cold, the specialist it calls already warm).
    """
    auth = GoogleBearerAuth()
    urls = endpoints()
    uc = {u.id: u for u in USE_CASES}
    plan = {
        "X": [("orchestrator", "UC-3", "chain_cold"), ("orchestrator", "UC-3", "chain_warm")],
        "Y": [
            ("policy_agent", "UC-1", "policy_cold"),
            ("status_agent", "UC-2", "status_cold"),
            ("orchestrator", "UC-1", "orchestrator_cold"),
        ],
    }
    rows: list[dict] = []
    for cycle, kind in enumerate(pattern):
        print(f"[{_jst()} JST] cycle {cycle} ({kind}): idle {wait:.0f}s", flush=True)
        time.sleep(wait)
        for role, uc_id, label in plan[kind]:
            case = uc[uc_id]
            r = send(urls[role], case.question, case.user_id, auth)
            ok = r.get("http") == 200 and all(f in r.get("text", "") for f in case.expect)
            rows.append(
                {
                    "cycle": cycle,
                    "kind": kind,
                    "label": label,
                    "role": role,
                    "uc": uc_id,
                    "at_jst": _jst(),
                    "http": r.get("http"),
                    "seconds": r["seconds"],
                    "state": r.get("state"),
                    "answered": ok,
                    "error": r.get("error"),
                }
            )
            print(rows[-1], flush=True)
            time.sleep(13)  # stay under the A2A quotas (10 requests/min)
        save("runtime-chain-partial", {"pattern": pattern, "wait": wait, "rows": rows})
    return rows


def save(name: str, payload: dict) -> Path:
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"{name}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("what", choices=["uc", "chain"])
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--pattern", default="XYXYX")
    parser.add_argument("--wait", type=float, default=1000.0)
    parser.add_argument("--pace", type=float, default=0.0, help="seconds between calls")
    args = parser.parse_args()
    started = datetime.now(UTC).isoformat()
    if args.what == "chain":
        rows = run_chain(args.pattern, args.wait)
        print(
            save(
                "runtime-chain",
                {"started_at": started, "wait": args.wait, "pattern": args.pattern, "rows": rows},
            )
        )
        return
    rows = run_uc(args.repeat, args.pace)
    print(save("runtime-uc", {"started_at": started, "pace_seconds": args.pace, "rows": rows}))


if __name__ == "__main__":
    main()
