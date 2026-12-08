"""RV-1 to RV-5 of predictions/team_ui_followup.yaml, against screen.py. Takes about an hour
because RV-4 waits for the ID token to expire. Run from `shared/expense`:

    GOOGLE_CLOUD_PROJECT=... uv run python ../../articles/06-team-ui/revocation.py LAB_FILE

It uses three accounts of its own (F, G, H) and deletes them at the end. Tokens, passwords
and addresses are never written out.
"""

from __future__ import annotations

import base64
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

import httpx
from google.cloud import firestore

RESULTS = Path(__file__).parent / "results" / "rows.jsonl"
RELAY = "http://127.0.0.1:8765"
IDP = "https://identitytoolkit.googleapis.com/v1"
PROJECT = os.environ["GOOGLE_CLOUD_PROJECT"]
KEY = json.loads(Path(sys.argv[1]).read_text())["apiKey"]
http = httpx.Client(timeout=90)


def record(item: str, **row) -> None:
    line = json.dumps({"item": item, "at": time.strftime("%FT%T"), **row}, ensure_ascii=False)
    print(line, flush=True)
    with RESULTS.open("a") as f:
        f.write(line + "\n")


def admin(method: str, body: dict) -> dict:
    token = subprocess.check_output(["gcloud", "auth", "print-access-token"], text=True).strip()
    r = http.post(
        f"{IDP}/projects/{PROJECT}/{method}",
        headers={"Authorization": f"Bearer {token}", "x-goog-user-project": PROJECT},
        json=body,
    )
    r.raise_for_status()
    return r.json()


def reason(r: httpx.Response) -> str:
    return "" if r.status_code == 200 else r.json()["error"]["message"].split(" ")[0]


def sign_in(user: dict) -> httpx.Response:
    return http.post(
        f"{IDP}/accounts:signInWithPassword",
        params={"key": KEY},
        json={"email": user["email"], "password": user["password"], "returnSecureToken": True},
    )


def refresh(user: dict) -> dict:
    r = http.post(
        "https://securetoken.googleapis.com/v1/token",
        params={"key": KEY},
        data={"grant_type": "refresh_token", "refresh_token": user["refresh"]},
    )
    return {"refresh_status": r.status_code, "refresh_reason": reason(r)}


def me(user: dict) -> int:
    headers = {"Authorization": f"Bearer {user['token']}"}
    return http.get(f"{RELAY}/api/me", headers=headers).status_code


def main() -> None:
    db = firestore.Client(project=PROJECT, database="lab-a06-db")
    users = {}
    try:
        for name in "FGH":
            user = {
                "email": f"lab-a06-{name.lower()}@example.com",
                "password": secrets.token_urlsafe(18),
            }
            user["uid"] = admin("accounts", {k: user[k] for k in ("email", "password")})["localId"]
            users[name] = user
            row = {"actor_id": f"emp-{name.lower()}", "name": name, "team": "sales"}
            db.collection("users").document(user["uid"]).set(row | {"role": "member"})
            signed = sign_in(user).json()
            user["token"], user["refresh"] = signed["idToken"], signed["refreshToken"]
            payload = user["token"].split(".")[1]
            claims = json.loads(base64.urlsafe_b64decode(payload + "=="))
            user["exp"] = claims["exp"]
            record(
                "RV before",
                user=name,
                status=me(user),
                lifetime_seconds=claims["exp"] - claims["iat"],
            )

        f, g, h = users["F"], users["G"], users["H"]
        admin("accounts:update", {"localId": f["uid"], "disableUser": True})
        record("RV-1 disabled", status=me(f))
        again = sign_in(f)
        record(
            "RV-3 disabled",
            sign_in_status=again.status_code,
            sign_in_reason=reason(again),
            **refresh(f),
        )
        time.sleep(2)
        admin("accounts:update", {"localId": g["uid"], "validSince": str(int(time.time()))})
        record("RV-2 revoked", status=me(g), **refresh(g))
        db.collection("users").document(h["uid"]).delete()
        record("RV-5 removed from the table", status=me(h))

        for offset in (-60, 30):
            for name, user in (("F", f), ("G", g)):
                time.sleep(max(0, user["exp"] + offset - time.time()))
                record("RV-4", user=name, seconds_from_expiry=offset, status=me(user))
    finally:
        for user in users.values():
            admin("accounts:delete", {"localId": user["uid"]})
            db.collection("users").document(user["uid"]).delete()
        record("RV cleanup", deleted=len(users))


if __name__ == "__main__":
    main()
