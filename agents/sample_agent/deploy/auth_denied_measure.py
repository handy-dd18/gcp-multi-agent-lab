"""Remove and restore the caller's role with Terraform and record when `get` and `query` change.

    CALLER_SA=... RUNTIME_RESOURCE_NAME=... GOOGLE_CLOUD_PROJECT=... \\
    uv run python -m deploy.auth_denied_measure --infra <terraform dir> --out <file.jsonl> \\
        -- -var custom_role_suffix=V2

Each line of the output is one call. `t` is the number of seconds since `terraform apply` of the
current phase finished. `query` uses a handle fetched while the role was granted, so its denial can
be seen even after `get` is denied.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import time

from .auth_denied_probe import caller_credentials

MASKS = (
    (re.compile(r"projects/[^/'\" ]+"), "projects/<PROJECT>"),
    (re.compile(r"reasoningEngines/\d+"), "reasoningEngines/<ID>"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "<EMAIL>"),
)


def mask(text: str) -> str:
    for pattern, replacement in MASKS:
        text = pattern.sub(replacement, text)
    return text


def timed(action) -> dict:
    begin = time.monotonic()
    try:
        action()
        ok, error = True, ""
    except Exception as exc:  # the form of the failure is what we record
        ok, error = False, mask(f"{type(exc).__name__}: {exc}")[:400]
    return {"ok": ok, "seconds": round(time.monotonic() - begin, 2), "error": error}


def main() -> None:
    import agentplatform

    parser = argparse.ArgumentParser()
    parser.add_argument("--infra", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--limit", type=int, default=480, help="seconds per phase")
    parser.add_argument("terraform_args", nargs="*")
    args = parser.parse_args()

    client = agentplatform.Client(
        project=os.environ["GOOGLE_CLOUD_PROJECT"],
        location=os.environ.get("AGENT_RUNTIME_LOCATION", "us-central1"),
        credentials=caller_credentials(os.environ["CALLER_SA"]),
    )
    name = os.environ["RUNTIME_RESOURCE_NAME"]
    held = client.runtimes.get(name=name)

    def query() -> None:
        events = list(held.stream_query(user_id="probe", message="こんにちは"))
        if not events:
            raise RuntimeError("no events")
        if "code" in events[0] and "content" not in str(events[0]):
            raise RuntimeError(str(events[0]))

    out = open(args.out, "a", encoding="utf-8")

    def record(phase: str, since: float) -> dict:
        row = {"phase": phase, "t": round(time.monotonic() - since, 1)}
        row["at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        row["get"] = timed(lambda: client.runtimes.get(name=name))
        row["query"] = timed(query)
        out.write(json.dumps(row, ensure_ascii=False) + "\n")
        out.flush()
        print(phase, row["t"], "get", row["get"]["ok"], "query", row["query"]["ok"], flush=True)
        return row

    def apply(grant: bool) -> float:
        command = ["terraform", f"-chdir={args.infra}", "apply", "-auto-approve", "-no-color"]
        command += [f"-var=grant_caller_role={str(grant).lower()}", *args.terraform_args]
        subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
        return time.monotonic()

    def until(phase: str, since: float, wanted: bool) -> None:
        streak = 0
        while streak < 3 and time.monotonic() - since < args.limit:
            row = record(phase, since)
            changed = row["get"]["ok"] is wanted and row["query"]["ok"] is wanted
            streak = streak + 1 if changed else 0
            time.sleep(8)

    start = time.monotonic()
    for _ in range(3):
        record("granted", start)
    until("revoked", apply(False), wanted=False)
    until("restored", apply(True), wanted=True)


if __name__ == "__main__":
    main()
