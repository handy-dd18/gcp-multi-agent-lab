"""T-16 (U-8): can a second server process resubscribe to a task that the first one is running?

Two status_agent A2A servers share one SQLite task store. A runs a streaming task that is kept
`working` by a model delay. We then call SubscribeToTask on B (another process) and on A (the
control), and GetTask on B before and after A finishes.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
import yaml

from expense.common import faults
from expense.common.a2a_support import AGENT_CARD_PATH

from .system import ROOT, _free_port

ROLE = "status_agent"
CONTEXT = "ctx-resubscribe"
MODEL_DELAY_SECONDS = 4.0  # two model calls per request, so the task runs about 8 seconds
OBSERVE_SECONDS = 25.0  # how long a resubscription is watched
HEADERS = {"A2A-Version": "1.0"}


def _body(method: str, params: dict) -> dict:
    return {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}


def _state(task: dict | None) -> str | None:
    return ((task or {}).get("status") or {}).get("state")


def _kind(result: dict) -> str:
    """Name an event of a stream: a task snapshot, or the kind of update it carries."""
    if "task" in result:
        return f"task:{_state(result['task'])}"
    if "statusUpdate" in result:
        return f"status:{_state(result['statusUpdate'])}"
    if "artifactUpdate" in result:
        return "artifact"
    if "message" in result:
        return "message"
    return "other:" + ",".join(sorted(result))


def stream_events(base: str, method: str, params: dict, seconds: float, sink: list) -> None:
    """Read an SSE response for at most `seconds`, appending (elapsed, kind) or an error."""
    started = time.monotonic()
    try:
        with httpx.stream(
            "POST",
            base + "/",
            json=_body(method, params),
            headers=HEADERS,
            timeout=httpx.Timeout(10.0, read=seconds),
        ) as reply:
            sink.append((round(time.monotonic() - started, 2), f"http:{reply.status_code}"))
            for line in reply.iter_lines():
                if not line.startswith("data:"):
                    continue
                data = json.loads(line[5:])
                elapsed = round(time.monotonic() - started, 2)
                if "error" in data:
                    sink.append((elapsed, "error:" + data["error"].get("message", "")))
                else:
                    sink.append((elapsed, _kind(data["result"])))
            sink.append((round(time.monotonic() - started, 2), "stream_closed"))
    except httpx.ReadTimeout:
        sink.append((round(time.monotonic() - started, 2), "no_event_until_timeout"))
    except httpx.HTTPError as exc:
        sink.append((round(time.monotonic() - started, 2), f"http_error:{type(exc).__name__}"))


def get_task(base: str, task_id: str) -> dict:
    reply = httpx.post(
        base + "/", json=_body("GetTask", {"id": task_id}), headers=HEADERS, timeout=10
    ).json()
    return reply.get("result") or {"error": reply.get("error")}


class Server:
    def __init__(self, env: dict[str, str], port: int) -> None:
        self.env = {**os.environ, **env, "AGENT_ROLE": ROLE, "PORT": str(port)}
        self.env["MODEL_BACKEND"] = "stub"
        self.base = f"http://127.0.0.1:{port}"
        self.proc: subprocess.Popen | None = None

    def start(self) -> None:
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "server.main"],
            cwd=ROOT,
            env=self.env,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                if httpx.get(self.base + AGENT_CARD_PATH, timeout=1.0).status_code == 200:
                    return
            except httpx.HTTPError:
                time.sleep(0.2)
        raise TimeoutError("server did not start")

    def stop(self) -> None:
        if self.proc:
            self.proc.terminate()
            self.proc.wait(timeout=10)
            self.proc = None


def measure() -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        fault_file = Path(tmp) / "faults.json"
        env = {
            "TASK_STORE": "sqlite",
            "TASK_SQLITE_PATH": str(Path(tmp) / "tasks.db"),
            "SESSION_BACKEND": "memory",
            "FAULT_FILE": str(fault_file),
        }
        a, b = Server(env, _free_port()), Server(env, _free_port())
        try:
            a.start()
            b.start()
            faults.activate(
                fault_file,
                [faults.Fault(point="model", kind="delay", seconds=MODEL_DELAY_SECONDS)],
            )
            message = {
                "messageId": "m-resub",
                "role": "ROLE_USER",
                "parts": [{"text": "APP-0001 の状況は？"}],
                "contextId": CONTEXT,
            }
            origin: list = []
            sender = threading.Thread(
                target=stream_events,
                args=(a.base, "SendStreamingMessage", {"message": message}, 60, origin),
                daemon=True,
            )
            sender.start()
            # The first event of the stream is the task; wait for its id.
            task_id = None
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline and task_id is None:
                time.sleep(0.2)
                task_id = _task_id_from_store(Path(tmp) / "tasks.db")
            if task_id is None:
                raise RuntimeError("the task did not appear in the store")

            before = get_task(b.base, task_id)
            on_b: list = []
            on_a: list = []
            watchers = [
                threading.Thread(
                    target=stream_events,
                    args=(b.base, "SubscribeToTask", {"id": task_id}, OBSERVE_SECONDS, on_b),
                    daemon=True,
                ),
                threading.Thread(
                    target=stream_events,
                    args=(a.base, "SubscribeToTask", {"id": task_id}, OBSERVE_SECONDS, on_a),
                    daemon=True,
                ),
            ]
            for w in watchers:
                w.start()
            # A stream that never ends must not hang the run: wait to a fixed deadline.
            end = time.monotonic() + 60
            for t in (sender, *watchers):
                t.join(max(0.0, end - time.monotonic()))
            after = get_task(b.base, task_id)
            return {
                "model_delay_seconds": MODEL_DELAY_SECONDS,
                "origin_stream_on_a": origin,
                "get_task_on_b_while_running": _state(before),
                "subscribe_on_a_control": on_a,
                "subscribe_on_b": on_b,
                "get_task_on_b_after_finish": _state(after),
            }
        finally:
            a.stop()
            b.stop()


def _task_id_from_store(db: Path) -> str | None:
    import sqlite3

    if not db.exists():
        return None
    try:
        with sqlite3.connect(db, timeout=2) as conn:
            row = conn.execute("SELECT id FROM tasks LIMIT 1").fetchone()
    except sqlite3.Error:
        return None
    return row[0] if row else None


def judge(data: dict) -> dict[str, str]:
    # Drop the HTTP status line so that the first entry is the first event of the stream.
    on_a = [k for _, k in data["subscribe_on_a_control"] if not k.startswith("http:")]
    on_b = [k for _, k in data["subscribe_on_b"] if not k.startswith("http:")]
    return {
        "Q-1": "found_working"
        if data["get_task_on_b_while_running"] == "TASK_STATE_WORKING"
        else f"other:{data['get_task_on_b_while_running']}",
        "Q-2": "completed_received"
        if on_a and on_a[0].startswith("task:") and any("COMPLETED" in k for k in on_a)
        else "not_received",
        "Q-3": "snapshot_returned" if any(k.startswith("task:") for k in on_b) else "no_snapshot",
        "Q-4": "terminal_event_received"
        if any("COMPLETED" in k for k in on_b[1:])
        else "no_terminal_event",
        "Q-5": "found_completed"
        if data["get_task_on_b_after_finish"] == "TASK_STATE_COMPLETED"
        else f"other:{data['get_task_on_b_after_finish']}",
    }


def run(article: Path) -> Path:
    data = measure()
    result = {
        "started_at": datetime.now(UTC).isoformat(),
        "observed": data,
        "judged": judge(data),
    }
    out = article / "results"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"resubscribe-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def report(article: Path) -> str:
    files = sorted((article / "results").glob("resubscribe-*.json"))
    if not files:
        return "（結果がありません）\n"
    result = json.loads(files[-1].read_text(encoding="utf-8"))
    prediction = yaml.safe_load((article / "predictions" / "resubscribe.yaml").read_text("utf-8"))
    lines = ["| 項目 | 内容 | 予測 | 実測 | 一致 |", "| --- | --- | --- | --- | --- |"]
    for item, spec in prediction["items"].items():
        actual = judge(result["observed"]).get(item, "（未測定）")
        match = "○" if actual == spec["prediction"] else "×"
        lines.append(f"| {item} | {spec['question']} | {spec['prediction']} | {actual} | {match} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    article = Path(__file__).resolve().parents[3] / "articles" / "02-split-unit"
    if sys.argv[1:] == ["run"]:
        print(run(article))
    elif sys.argv[1:] == ["report"]:
        print(report(article), end="")
    else:
        raise SystemExit("usage: python -m experiments.resubscribe run|report")
