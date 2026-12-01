"""T-12: what survives a restart of an A2A server, for each session and task backend."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
import yaml

from expense.common.a2a_support import AGENT_CARD_PATH

from .system import ROOT, _free_port

ROLE = "policy_agent"
CONTEXT = "ctx-restart"
USER = f"A2A_USER_{CONTEXT}"  # the user_id ADK gives an unauthenticated caller
CONFIGS = {
    "memory": {"SESSION_BACKEND": "memory", "TASK_STORE": "memory"},
    "sqlite": {"SESSION_BACKEND": "sqlite", "TASK_STORE": "sqlite"},
}


def _rpc(base: str, method: str, params: dict) -> dict:
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    headers = {"A2A-Version": "1.0"}
    return httpx.post(base + "/", json=body, headers=headers, timeout=20).json()


def _send(base: str, text: str, message_id: str) -> dict:
    message = {
        "messageId": message_id,
        "role": "ROLE_USER",
        "parts": [{"text": text}],
        "contextId": CONTEXT,
    }
    return _rpc(base, "SendMessage", {"message": message})


def _events(base: str) -> int:
    reply = httpx.get(
        base + "/_debug/session", params={"user_id": USER, "session_id": CONTEXT}, timeout=10
    )
    return reply.json()["events"]


class Server:
    def __init__(self, env: dict[str, str], port: int) -> None:
        self.env = {**os.environ, **env, "AGENT_ROLE": ROLE, "PORT": str(port)}
        self.env |= {"MODEL_BACKEND": "stub", "EXPENSE_DEBUG_ROUTES": "true"}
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


def measure(backend: str) -> dict:
    workdir = Path(tempfile.mkdtemp(prefix="restart-"))
    env = {
        **CONFIGS[backend],
        "SQLITE_PATH": str(workdir / "sessions.db"),
        "TASK_SQLITE_PATH": str(workdir / "tasks.db"),
    }
    server = Server(env, _free_port())
    server.start()
    try:
        first = _send(server.base, "宿泊費の上限を教えて", "m-1")
        task_id = first["result"]["task"]["id"]
        before = {
            "events": _events(server.base),
            "task_found": "result" in _rpc(server.base, "GetTask", {"id": task_id}),
        }
        server.stop()
        server.start()  # the restart
        after_task = _rpc(server.base, "GetTask", {"id": task_id})
        after = {"events": _events(server.base), "task_found": "result" in after_task}
        follow = _send(server.base, "交通費の規程も教えて", "m-2")
        follow_up = {
            "error": "error" in follow,
            "events": _events(server.base),
        }
    finally:
        server.stop()
    return {"before": before, "after_restart": after, "follow_up": follow_up}


def judge(backend: str, data: dict) -> dict[str, str]:
    """Turn the raw observations into the vocabulary of the predictions."""
    session = "R-1" if backend == "memory" else "R-2"
    task = "R-3" if backend == "memory" else "R-4"
    follow = "R-5" if backend == "memory" else "R-6"
    single_turn = data["before"]["events"]
    follow_up = data["follow_up"]
    if follow_up["error"]:
        outcome = "error"
    elif follow_up["events"] > single_turn:
        outcome = "history_continues"
    else:
        outcome = "no_error_history_empty"
    return {
        session: "kept" if data["after_restart"]["events"] >= single_turn > 0 else "lost",
        task: "kept" if data["after_restart"]["task_found"] else "lost",
        follow: outcome,
    }


def run(article: Path) -> Path:
    result = {"started_at": datetime.now(UTC).isoformat(), "backends": {}}
    for backend in CONFIGS:
        data = measure(backend)
        result["backends"][backend] = {"observed": data, "judged": judge(backend, data)}
    out = article / "results"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"restart-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def report(article: Path) -> str:
    files = sorted((article / "results").glob("restart-*.json"))
    if not files:
        return "（結果がありません）\n"
    result = json.loads(files[-1].read_text(encoding="utf-8"))
    prediction = yaml.safe_load((article / "predictions" / "restart.yaml").read_text("utf-8"))
    judged = {k: v for b in result["backends"].values() for k, v in b["judged"].items()}
    lines = ["| 項目 | 内容 | 予測 | 実測 | 一致 |", "| --- | --- | --- | --- | --- |"]
    for item, spec in prediction["items"].items():
        actual = judged.get(item, "（未測定）")
        match = "○" if actual == spec["prediction"] else "×"
        lines.append(f"| {item} | {spec['question']} | {spec['prediction']} | {actual} | {match} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    article = Path(__file__).resolve().parents[3] / "articles" / "01-base-and-state"
    if sys.argv[1:] == ["run"]:
        print(run(article))
    elif sys.argv[1:] == ["report"]:
        print(report(article), end="")
    else:
        raise SystemExit("usage: python -m experiments.restart run|report")
