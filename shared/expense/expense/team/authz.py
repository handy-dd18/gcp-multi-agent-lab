"""Who may use which conversation and which specialist (spec 003).

A conversation is owned by a (team, role) pair, never by a person. Everything here is decided
from the directory, which is read on every request, so a change applies to the next request.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

TEAMS = ("sales", "accounting")
RANK = {"member": 0, "manager": 1}
SPECIALISTS = ("policy_agent", "status_agent")

# REQ-AGT-01: the specialists each (team, role) may use.
PERMISSIONS: Mapping[str, tuple[str, ...]] = {
    "sales.member": ("policy_agent",),
    "sales.manager": ("policy_agent", "status_agent"),
    "accounting.member": ("policy_agent", "status_agent"),
    "accounting.manager": ("policy_agent", "status_agent"),
}


class Forbidden(Exception):
    pass


@dataclass(frozen=True)
class Principal:
    actor_id: str  # the person, as the business data knows them
    name: str  # recorded as the speaker of a message
    team: str
    role: str


@dataclass(frozen=True)
class Owner:
    team: str
    role: str

    @property
    def id(self) -> str:
        """The ADK `user_id` of the conversation (and so the scope of its memory)."""
        return f"{self.team}.{self.role}"


class Directory(Protocol):
    def principal(self, uid: str) -> Principal | None: ...

    def agents(self, owner_id: str) -> tuple[str, ...]: ...


class StaticDirectory:
    def __init__(
        self,
        users: dict[str, Principal],
        permissions: Mapping[str, tuple[str, ...]] = PERMISSIONS,
    ) -> None:
        self.users = users
        self.permissions = permissions

    def principal(self, uid: str) -> Principal | None:
        return self.users.get(uid)

    def agents(self, owner_id: str) -> tuple[str, ...]:
        return tuple(self.permissions.get(owner_id, ()))


class FirestoreDirectory:
    """`users/{uid}` and `permissions/{team.role}`. No cache (REQ-CHG-01)."""

    def __init__(self, client: Any) -> None:
        self.client = client

    def principal(self, uid: str) -> Principal | None:
        row = self.client.collection("users").document(uid).get().to_dict()
        if not row:
            return None
        return Principal(row["actor_id"], row["name"], row["team"], row["role"])

    def agents(self, owner_id: str) -> tuple[str, ...]:
        row = self.client.collection("permissions").document(owner_id).get().to_dict()
        return tuple(row["agents"]) if row else ()


def can_access(principal: Principal, owner: Owner) -> bool:
    """REQ-SES-02 to 05: same team, and the same or a higher role. Unknown values are denied."""
    if owner.team not in TEAMS or owner.role not in RANK or principal.role not in RANK:
        return False
    return principal.team == owner.team and RANK[principal.role] >= RANK[owner.role]


def require_access(principal: Principal, owner: Owner) -> None:
    if not can_access(principal, owner):
        raise Forbidden("this conversation is not yours")


# "ui_only" exists only to measure what leaks when the screen is the only guard (REQ-AGT-04).
GATES = ("owner", "ui_only")


def allowed_agents(
    directory: Directory, principal: Principal, owner: Owner, gate: str = "owner"
) -> list[str]:
    """The specialists one message may call (REQ-AGT-01, 03): those of the conversation's
    owner, never more than the speaker's own."""
    if gate not in GATES:
        raise ValueError(f"gate must be one of {GATES}: {gate}")
    require_access(principal, owner)
    if gate == "ui_only":
        return list(SPECIALISTS)
    own = directory.agents(Owner(principal.team, principal.role).id)
    return [a for a in directory.agents(owner.id) if a in own]
