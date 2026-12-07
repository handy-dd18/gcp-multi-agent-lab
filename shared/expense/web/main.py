"""Cloud Run entry point. Needs GOOGLE_CLOUD_PROJECT, AGENT_RESOURCE, FIRESTORE_DATABASE,
IDENTITY_API_KEY; AGENT_GATE is `owner` (default) or `ui_only` (measurement only)."""

from __future__ import annotations

import os

import google.auth
import uvicorn
from google.auth.transport.requests import Request
from google.cloud import firestore
from google.oauth2 import id_token

from expense.common.a2a_support import GoogleBearerAuth
from expense.team.agent import state_delta
from expense.team.authz import FirestoreDirectory
from expense.team.backend import RuntimeBackend

from .app import create_app


def firebase_verifier(project: str):
    request = Request()

    def verify(token: str) -> str:
        claims = id_token.verify_firebase_token(token, request, audience=project)
        if claims.get("iss") != f"https://securetoken.google.com/{project}":
            raise ValueError("wrong issuer")
        if not claims.get("sub"):
            raise ValueError("no subject")
        return claims["sub"]

    return verify


def main() -> None:
    project = os.environ["GOOGLE_CLOUD_PROJECT"]
    google.auth.default()  # fail at start, not at the first request
    app = create_app(
        verify=firebase_verifier(project),
        directory=FirestoreDirectory(
            firestore.Client(project=project, database=os.environ["FIRESTORE_DATABASE"])
        ),
        backend=RuntimeBackend(os.environ["AGENT_RESOURCE"], GoogleBearerAuth()),
        state_delta=state_delta,
        gate=os.environ.get("AGENT_GATE", "owner"),
        api_key=os.environ.get("IDENTITY_API_KEY", ""),
    )
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))


if __name__ == "__main__":
    main()
