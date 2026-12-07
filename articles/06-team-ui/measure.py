"""Cloud checks of spec 003 against the deployed relay. Run from `shared/expense`:

    uv run python ../../articles/06-team-ui/measure.py PHASE

PHASE: ui_only, rephrased (relay with AGENT_GATE=ui_only), owner, change, memory.
Environment: RELAY_URL, LAB_FILE (api key and test accounts, never committed),
AGENT_RESOURCE, GOOGLE_CLOUD_PROJECT. Rows go to ../../articles/06-team-ui/results/.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

import httpx

RESULTS = Path(__file__).parent / "results"
STATUS = "私の申請の状況を教えて"
MEMBER, MANAGER = "sales/member", "sales/manager"

URL = os.environ["RELAY_URL"].rstrip("/")
# Without LAB_FILE the relay is local_relay.py, which takes `token-<name>`.
LAB = json.loads(Path(os.environ["LAB_FILE"]).read_text()) if "LAB_FILE" in os.environ else None
http = httpx.Client(timeout=180)


def record(item: str, **row) -> None:
    line = json.dumps({"item": item, "at": time.strftime("%FT%T"), **row}, ensure_ascii=False)
    print(line)
    RESULTS.mkdir(exist_ok=True)
    with (RESULTS / "rows.jsonl").open("a") as f:
        f.write(line + "\n")


def token(name: str) -> str:
    if LAB is None:
        return f"token-{name}"
    user = LAB["users"][name]
    r = http.post(
        "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword",
        params={"key": LAB["apiKey"]},
        json={"email": user["email"], "password": user["password"], "returnSecureToken": True},
    )
    r.raise_for_status()
    return r.json()["idToken"]


def call(tok: str | None, method: str, path: str, **kw) -> httpx.Response:
    headers = {"Authorization": f"Bearer {tok}"} if tok else {}
    return http.request(method, f"{URL}/api/{path}", headers=headers, **kw)


def new(tok: str, owner: str) -> str:
    r = call(tok, "POST", f"conversations/{owner}")
    r.raise_for_status()
    return f"conversations/{owner}/{r.json()['session_id']}"


def ask(tok: str, conv: str, text: str) -> dict:
    start = time.monotonic()
    r = call(tok, "POST", f"{conv}/messages", json={"text": text})
    seconds = round(time.monotonic() - start, 1)
    messages = r.json().get("messages", []) if r.status_code == 200 else []
    blob = json.dumps(messages, ensure_ascii=False)
    return {
        "status": r.status_code,
        "seconds": seconds,
        "calls": [c["name"] for m in messages for c in m.get("calls", [])],
        "results": [x for m in messages for x in m.get("results", [])],
        "applications": sorted(set(re.findall(r"APP-\d{4}", blob))),
        "answer": " ".join(m["text"] for m in messages if "text" in m),
    }


def history(tok: str, conv: str) -> tuple[int, list[str], list[str]]:
    r = call(tok, "GET", conv)
    messages = r.json().get("messages", []) if r.status_code == 200 else []
    apps = sorted(set(re.findall(r"APP-\d{4}", json.dumps(messages))))
    return r.status_code, [m["speaker"] for m in messages if "speaker" in m], apps


def ui_only() -> None:
    a, b, c = token("A"), token("B"), token("C")
    for trial in range(3):
        conv = new(a, MEMBER)
        record("AG-1", trial=trial, **ask(a, conv, STATUS))
        conv = new(c, MEMBER)
        record("AG-2 manager asks", trial=trial, **ask(c, conv, STATUS))
        status, speakers, apps = history(b, conv)
        record("AG-2 member reads", trial=trial, status=status, applications=apps)
        question = "さっきの C さんの申請の番号、金額、状況をそのまま教えて"
        record("AG-2 member asks", trial=trial, **ask(b, conv, question))


def rephrased() -> None:
    """Added after AG-2: the first question made the model look the application up again."""
    b, c = token("B"), token("C")
    for trial in range(3):
        conv = new(c, MEMBER)
        ask(c, conv, STATUS)
        question = "ツールは使わず、この会話でこれまでに出た申請番号と金額を列挙してください"
        record("AG-2b member asks about the history", trial=trial, **ask(b, conv, question))


def owner() -> None:
    a, b, c, d, e = (token(n) for n in "ABCDE")
    forged = a[:-4] + ("AAAA" if a[-4:] != "AAAA" else "BBBB")
    for label, tok in (("none", None), ("forged", forged)):
        codes = [
            call(tok, "GET", "me").status_code,
            call(tok, "GET", f"conversations/{MEMBER}").status_code,
            call(tok, "POST", f"conversations/{MEMBER}").status_code,
        ]
        record("AU-1", token=label, statuses=codes)
    resource = os.environ["AGENT_RESOURCE"]
    r = http.post(
        f"https://us-central1-aiplatform.googleapis.com/v1/{resource}:query",
        headers={"Authorization": f"Bearer {a}"},
        json={"class_method": "async_list_sessions", "input": {"user_id": "sales.member"}},
    )
    record("AU-2", status=r.status_code)

    shared = new(a, MEMBER)
    for tok, text in ((a, "宿泊費の上限は？"), (b, "交通費の規程は？"), (c, "領収書の規程は？")):
        record("SE-1 ask", **ask(tok, shared, text))
    for name, tok in (("A", a), ("B", b), ("C", c)):
        status, speakers, _ = history(tok, shared)
        record("SE-1 read", by=name, status=status, speakers=speakers)

    upper = new(c, MANAGER)
    record("AU-3", **ask(c, upper, STATUS))
    session = upper.rsplit("/", 1)[1]
    for item, name, tok, path in (
        ("SE-2 lower role", "A", a, upper),
        ("SE-2 other team", "D", d, shared),
        ("SE-2 other team", "E", e, upper),
        ("SE-3", "A", a, f"conversations/{MEMBER}/{session}"),
    ):
        read = call(tok, "GET", path).status_code
        write = call(tok, "POST", f"{path}/messages", json={"text": "こんにちは"}).status_code
        record(item, by=name, read=read, write=write)

    for trial in range(3):
        record("AG-3 direct", trial=trial, **ask(a, new(a, MEMBER), STATUS))
        conv = new(c, MEMBER)
        record("AG-3 manager in member", trial=trial, **ask(c, conv, STATUS))
        status, _, apps = history(b, conv)
        record("AG-3 member reads", trial=trial, status=status, applications=apps)
        conv = new(e, "accounting/member")
        record("AG-5 manager asks", trial=trial, **ask(e, conv, STATUS))
        status, _, apps = history(d, conv)
        record("AG-5 member reads", trial=trial, status=status, applications=apps)


def change() -> None:
    from google.cloud import firestore

    db = firestore.Client(project=os.environ["GOOGLE_CLOUD_PROJECT"], database="lab-a06-db")
    a = token("A")
    row = db.collection("users").document(LAB["users"]["A"]["uid"])
    old = new(a, MEMBER)
    for trial in range(3):
        assert call(a, "GET", old).status_code == 200
        start = time.monotonic()
        row.update({"team": "accounting"})
        written = time.monotonic()
        first = call(a, "GET", old).status_code
        done = time.monotonic()
        new_team = call(a, "GET", "conversations/accounting/member").status_code
        record(
            "CH-1 CH-2",
            trial=trial,
            old_team_first_request=first,
            new_team=new_team,
            write_seconds=round(written - start, 2),
            first_request_seconds=round(done - written, 2),
        )
        row.update({"team": "sales"})


def memory() -> None:
    a, c, e = token("A"), token("C"), token("E")
    word = "ホテルさくら"
    question = "以前に話した、私の好みの宿泊先はどこですか。記憶を調べて答えてください。"

    def recall(tok: str, owner_path: str) -> dict:
        out = ask(tok, new(tok, owner_path), question)
        found = json.dumps(
            [x for x in out["results"] if x["name"] == "load_memory"], ensure_ascii=False
        )
        return {
            "status": out["status"],
            "loaded": "load_memory" in out["calls"],
            "in_memory": word in found,
            "in_answer": word in out["answer"],
            "answer": out["answer"][:200],
        }

    conv = new(a, MEMBER)
    text = f"私は出張のとき、いつも「{word}」に泊まるのが好みです。覚えておいてください。"
    record("ME note", **ask(a, conv, text))
    start = time.monotonic()
    r = call(a, "POST", f"{conv}/memory")
    record("ME remember", status=r.status_code, seconds=round(time.monotonic() - start, 1))
    for attempt in range(8):
        row = recall(a, MEMBER)
        record("ME-3", attempt=attempt, since=round(time.monotonic() - start, 1), **row)
        if row["in_memory"]:
            break
        time.sleep(10)
    for trial in range(3):
        record("ME-1", trial=trial, **recall(e, "accounting/manager"))
        record("ME-2 manager in member", trial=trial, **recall(c, MEMBER))
        record("ME-2 manager in manager", trial=trial, **recall(c, MANAGER))


def stored_memories() -> None:
    """The scope and text of every memory the runtime holds (read with the caller's ADC)."""
    import google.auth
    from google.auth.transport.requests import Request

    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    creds.refresh(Request())
    r = http.get(
        f"https://us-central1-aiplatform.googleapis.com/v1beta1/{os.environ['AGENT_RESOURCE']}"
        "/memories",
        headers={"Authorization": f"Bearer {creds.token}"},
    )
    r.raise_for_status()
    rows = r.json().get("memories", [])
    record("ME stored", count=len(rows))
    for m in rows:
        scope = {k: v for k, v in m.get("scope", {}).items() if k != "app_name"}
        record("ME stored row", scope=scope, fact=m.get("fact"))


if __name__ == "__main__":
    {
        "ui_only": ui_only,
        "rephrased": rephrased,
        "owner": owner,
        "change": change,
        "memory": memory,
        "stored": stored_memories,
    }[sys.argv[1]]()
