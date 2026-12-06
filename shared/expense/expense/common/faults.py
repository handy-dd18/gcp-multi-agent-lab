"""Fault injection by file (ADR-0006).

Injection points call `inject()` / `ainject()` with a point name. When the file named by
`FAULT_FILE` lists a fault for that point, the call raises or delays. Injecting is writing the
file (`activate`); restoring is deleting it (`clear`). When `FAULT_FILE` is unset, or the file
does not exist, every call is a no-op.

File format:

    {"faults": [{"point": "model", "kind": "rate_limit"},
                {"point": "a2a_server", "kind": "delay", "seconds": 5}]}
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import tempfile
import time
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

FAULT_FILE_ENV = "FAULT_FILE"

POINT_MODEL = "model"
POINT_SESSION_STORE = "session_store"
POINT_TASK_STORE = "task_store"
POINT_A2A_SERVER = "a2a_server"
POINT_RETRIEVER = "retriever"
POINT_INGEST = "ingest"
POINTS = (
    POINT_MODEL,
    POINT_SESSION_STORE,
    POINT_TASK_STORE,
    POINT_A2A_SERVER,
    POINT_RETRIEVER,
    POINT_INGEST,
)

Kind = Literal["error", "rate_limit", "delay", "drop"]
KINDS = ("error", "rate_limit", "delay", "drop")  # drop: the caller skips the operation silently


class InjectedFault(RuntimeError):
    """A failure raised on purpose by a fault injection point."""

    def __init__(self, point: str, message: str = "") -> None:
        self.point = point
        super().__init__(message or f"injected fault at {point}")


class InjectedRateLimit(InjectedFault):
    """A rate-limit style failure (the model maps it to HTTP 429)."""


@dataclass(frozen=True)
class Fault:
    point: str
    kind: Kind
    seconds: float = 0.0
    probability: float = 1.0
    message: str = ""
    # None: every caller of the point; otherwise one agent's name, or (session_store) one operation
    target: str | None = None

    def __post_init__(self) -> None:
        if self.point not in POINTS:
            raise ValueError(f"unknown fault point {self.point!r}; expected one of {POINTS}")
        if self.kind not in KINDS:
            raise ValueError(f"unknown fault kind {self.kind!r}; expected one of {KINDS}")
        if not 0.0 <= self.probability <= 1.0:
            raise ValueError("probability must be between 0 and 1")
        if self.seconds < 0:
            raise ValueError("seconds must not be negative")


def _resolve_path(path: str | os.PathLike[str] | None) -> Path | None:
    value = path if path is not None else os.environ.get(FAULT_FILE_ENV)
    return Path(value) if value else None


def load_faults(path: str | os.PathLike[str] | None = None) -> list[Fault]:
    """Read the active faults. Returns an empty list when no fault file is in use."""
    file = _resolve_path(path)
    if file is None or not file.exists():
        return []
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"fault file {file} is not valid JSON: {exc}") from exc
    return [Fault(**item) for item in data.get("faults", [])]


def activate(path: str | os.PathLike[str], faults: Iterable[Fault]) -> None:
    """Inject: write the fault file atomically so a reader never sees a partial file."""
    file = Path(path)
    file.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({"faults": [asdict(f) for f in faults]}, ensure_ascii=False)
    fd, tmp = tempfile.mkstemp(dir=file.parent, prefix=f".{file.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
        os.replace(tmp, file)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def clear(path: str | os.PathLike[str]) -> None:
    """Restore: delete the fault file."""
    Path(path).unlink(missing_ok=True)


def _selected(
    point: str,
    path: str | os.PathLike[str] | None,
    rng: random.Random | None,
    target: str | None = None,
) -> list:
    draw = (rng or random).random
    return [
        f
        for f in load_faults(path)
        if f.point == point and f.target in (None, target) and draw() < f.probability
    ]


def _raise_for(fault: Fault) -> None:
    if fault.kind == "rate_limit":
        raise InjectedRateLimit(fault.point, fault.message)
    if fault.kind == "error":
        raise InjectedFault(fault.point, fault.message)


def inject(
    point: str,
    *,
    path: str | os.PathLike[str] | None = None,
    rng: random.Random | None = None,
    target: str | None = None,
) -> None:
    """Apply the faults for `point` in synchronous code."""
    for fault in _selected(point, path, rng, target):
        if fault.kind == "delay":
            time.sleep(fault.seconds)
        else:
            _raise_for(fault)


def dropped(
    point: str,
    *,
    path: str | os.PathLike[str] | None = None,
    rng: random.Random | None = None,
    target: str | None = None,
) -> bool:
    """True when a `drop` fault applies: the caller skips the operation and reports success."""
    return any(f.kind == "drop" for f in _selected(point, path, rng, target))


async def ainject(
    point: str,
    *,
    path: str | os.PathLike[str] | None = None,
    rng: random.Random | None = None,
    target: str | None = None,
) -> None:
    """Apply the faults for `point` in asynchronous code."""
    for fault in _selected(point, path, rng, target):
        if fault.kind == "delay":
            await asyncio.sleep(fault.seconds)
        else:
            _raise_for(fault)
