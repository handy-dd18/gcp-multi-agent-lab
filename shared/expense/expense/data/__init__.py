"""Fictional expense policies and applications (REQ-ARC-04).

All data is invented and contains no real identifiers, so it can be published.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any

_DIR = Path(__file__).parent


@cache
def _load(name: str) -> tuple[dict[str, Any], ...]:
    return tuple(json.loads((_DIR / name).read_text(encoding="utf-8")))


def load_policies() -> list[dict[str, Any]]:
    return [dict(item) for item in _load("policies.json")]


def load_applications() -> list[dict[str, Any]]:
    return [dict(item) for item in _load("applications.json")]


def search_policies(query: str, limit: int = 3) -> list[dict[str, Any]]:
    """Return the policies that match `query`, best first.

    A policy scores one point per keyword found in the query, and one more if its title is.
    Ties are broken by id, so the result is deterministic.
    """
    scored = []
    for policy in load_policies():
        score = sum(1 for keyword in policy["keywords"] if keyword in query)
        score += 1 if policy["title"] in query else 0
        if score > 0:
            scored.append((-score, policy["id"], policy))
    scored.sort(key=lambda item: item[:2])
    return [policy for _, _, policy in scored[:limit]]


def get_application(application_id: str) -> dict[str, Any] | None:
    for application in load_applications():
        if application["id"] == application_id:
            return application
    return None


def list_applications(applicant: str) -> list[dict[str, Any]]:
    return [a for a in load_applications() if a["applicant"] == applicant]
