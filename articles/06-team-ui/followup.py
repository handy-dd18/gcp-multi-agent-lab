"""Follow-up checks (predictions/team_ui_followup.yaml). Run from `shared/expense`, with
local_relay.py running:

    RELAY_URL=http://127.0.0.1:8765 AGENT_RESOURCE=... \\
        uv run python ../../articles/06-team-ui/followup.py concurrent | memories | quota
"""

from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import google.auth
from google.auth.transport.requests import Request
from measure import STATUS, ask, call, history, http, new, record, token

FACTS = {
    "lodging": ("出張のとき、いつも「ホテルさくら」に泊まるのが好みです。", "出張でよく泊まる宿はどこですか"),
    "lunch": ("昼食は和食を選ぶことが多いです。", "昼ごはんの好みは何ですか"),
    "seat": ("新幹線では通路側の席を取ることにしています。", "列車の座席はどこを選びますか"),
    "meeting": ("定例会議は毎週火曜の10時からです。", "定例の打ち合わせはいつですか"),
    "receipt": ("領収書は毎週月曜にまとめて提出しています。", "領収書はいつ出していますか"),
    "language": ("資料は日本語で受け取りたいです。", "資料はどの言語がよいですか"),
}
WORDS = {
    "lodging": ("ホテルさくら",),
    "lunch": ("和食", "Japanese food", "Japanese cuisine"),
    "seat": ("通路", "aisle"),
    "meeting": ("火曜", "Tuesday"),
    "receipt": ("月曜", "Monday"),
    "language": ("日本語", "in Japanese"),
}


def concurrent() -> None:
    people = {n: token(n) for n in "DE"}
    for trial in range(5):
        conv = new(people["D"], "accounting/member")
        with ThreadPoolExecutor(2) as pool:
            sent = {n: pool.submit(ask, t, conv, STATUS) for n, t in people.items()}
        for name, future in sent.items():
            out = future.result()
            seen = json.dumps(out.pop("results"), ensure_ascii=False)
            own = sorted({w for w in ("APP-1004", "APP-1005") if w in seen})
            record("CO-1", trial=trial, by=name, tool_applications=own, **out)
        status, speakers, apps = history(people["D"], conv)
        messages = call(people["D"], "GET", conv).json()["messages"]
        record(
            "CO-2",
            trial=trial,
            status=status,
            speakers=speakers,
            applications=apps,
            events=[
                [m["author"], *[k for k in ("text", "calls", "results") if k in m]]
                for m in messages
            ],
        )


def _runtime(method: str, path: str, **kw):
    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    creds.refresh(Request())
    url = f"https://us-central1-aiplatform.googleapis.com/v1beta1/{os.environ['AGENT_RESOURCE']}"
    return http.request(
        method, url + path, headers={"Authorization": f"Bearer {creds.token}"}, **kw
    )


def _topic(fact: str) -> str:
    return next((k for k, words in WORDS.items() if any(w in fact for w in words)), "?")


def memories(only: str = "") -> None:
    """`only` redoes one topic whose generation request was refused, then searches again."""
    a = token("A")
    for topic, (fact, _) in FACTS.items():
        if only and topic != only:
            continue
        conv = new(a, "sales/member")
        said = ask(a, conv, f"{fact}覚えておいてください。")
        done = call(a, "POST", f"{conv}/memory")
        record("ME-4 note", topic=topic, status=said["status"], remember=done.status_code)
        time.sleep(5)
    time.sleep(60)
    rows = _runtime("GET", "/memories").json().get("memories", [])
    record("ME-4 stored", count=len(rows), facts=[m.get("fact") for m in rows])
    scope = rows[0]["scope"]
    for topic, (_, question) in FACTS.items():
        for top_k in (None, 10):
            params = {"searchQuery": question} | ({"topK": top_k} if top_k else {})
            r = _runtime(
                "POST",
                "/memories:retrieve",
                json={"scope": scope, "similaritySearchParams": params},
            )
            found = r.json().get("retrievedMemories", [])
            record(
                "ME-4 search",
                topic=topic,
                top_k=top_k or "default",
                status=r.status_code,
                topics=[_topic(x["memory"]["fact"]) for x in found],
                distances=[round(x.get("distance", 0), 4) for x in found],
            )


def quota() -> None:
    body = {"class_method": "async_list_sessions", "input": {"user_id": "sales.member"}}
    url = f"https://us-central1-aiplatform.googleapis.com/v1/{os.environ['AGENT_RESOURCE']}:query"
    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    creds.refresh(Request())
    headers = {"Authorization": f"Bearer {creds.token}"}
    start = time.monotonic()
    with ThreadPoolExecutor(5) as pool:
        for batch in range(30):  # at most 150 read-only calls, stop at the first 429
            replies = list(pool.map(lambda _: http.post(url, headers=headers, json=body), range(5)))
            refused = [r for r in replies if r.status_code == 429]
            if refused:
                break
    text = json.dumps(refused[0].json(), ensure_ascii=False) if refused else ""
    record(
        "QT",
        calls=(batch + 1) * 5,
        seconds=round(time.monotonic() - start, 1),
        refused=len(refused),
        body=text.replace(os.environ["AGENT_RESOURCE"].split("/")[1], "<PROJECT>"),
    )


if __name__ == "__main__":
    {"concurrent": concurrent, "memories": memories, "quota": quota}[sys.argv[1]](*sys.argv[2:])
