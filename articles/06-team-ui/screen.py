"""The screen and the relay on 127.0.0.1 with real Identity Platform and Firestore, for the
browser check. Run from `shared/expense`:

    GOOGLE_CLOUD_PROJECT=... uv run python ../../articles/06-team-ui/screen.py LAB_FILE AGENT_RESOURCE

LAB_FILE holds the login key and the test accounts; keep it outside the repository.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import uvicorn

sys.path.insert(0, os.getcwd())

from expense.common.a2a_support import GoogleBearerAuth  # noqa: E402
from expense.team.agent import state_delta  # noqa: E402
from expense.team.authz import FirestoreDirectory  # noqa: E402
from expense.team.backend import RuntimeBackend  # noqa: E402
from web.app import create_app  # noqa: E402
from web.main import firebase_verifier  # noqa: E402

if __name__ == "__main__":
    import google.auth
    from google.cloud import firestore

    lab = json.loads(Path(sys.argv[1]).read_text())
    project = os.environ.get("GOOGLE_CLOUD_PROJECT") or google.auth.default()[1]
    app = create_app(
        firebase_verifier(project),
        FirestoreDirectory(firestore.Client(project=project, database="lab-a06-db")),
        RuntimeBackend(sys.argv[2], GoogleBearerAuth()),
        state_delta,
        api_key=lab["apiKey"],
    )
    uvicorn.run(app, host="127.0.0.1", port=8765)
