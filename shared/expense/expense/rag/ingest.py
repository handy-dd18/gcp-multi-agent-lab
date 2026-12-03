"""Detect changes in the source files and ingest them (REQ-RAG-06 to 09, design 15.6).

The index state is one JSON file: a manifest (what was ingested from each path) and the chunks.
`plan` compares the source folder with the manifest and changes nothing. `apply` carries out the
plan one change at a time and saves the state after each change, so a failure in the middle
leaves a state that a second `apply` completes (convergence, REQ-RAG-09).
"""

from __future__ import annotations

import json
import os
import random
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from expense.common import faults

from .chunking import Chunk, chunk_document
from .documents import Document, load_documents

ADDED = "added"
CHANGED = "changed"
METADATA_ONLY = "metadata_only"
MOVED = "moved"
REMOVED = "removed"
UNCHANGED = "unchanged"
KINDS = (ADDED, CHANGED, METADATA_ONLY, MOVED, REMOVED, UNCHANGED)
# The order of applying: removals first, so a moved path never exists twice.
_ORDER = {REMOVED: 0, MOVED: 1, CHANGED: 2, METADATA_ONLY: 3, ADDED: 4, UNCHANGED: 5}


@dataclass(frozen=True)
class Change:
    kind: str
    path: str
    doc_id: str
    old_path: str | None = None  # for MOVED


@dataclass
class Entry:
    doc_id: str
    version: int
    body_hash: str
    meta_hash: str
    indexed_at: str


@dataclass
class IndexState:
    manifest: dict[str, Entry] = field(default_factory=dict)
    chunks: list[Chunk] = field(default_factory=list)

    @classmethod
    def load(cls, path: Path) -> IndexState:
        if not path.exists():
            return cls()
        raw = json.loads(path.read_text(encoding="utf-8"))
        chunks = [
            Chunk(**{**c, "allowed_departments": tuple(c["allowed_departments"])})
            for c in raw["chunks"]
        ]
        return cls({p: Entry(**e) for p, e in raw["manifest"].items()}, chunks)

    def save(self, path: Path) -> None:
        payload = json.dumps(
            {
                "manifest": {p: asdict(e) for p, e in sorted(self.manifest.items())},
                "chunks": [asdict(c) for c in self.chunks],
            },
            ensure_ascii=False,
            indent=1,
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise


def plan(source_dir: Path | str, state: IndexState) -> list[Change]:
    """Compare the source folder with the manifest. Changes nothing."""
    current = {d.path: d for d in load_documents(source_dir)}
    gone = {p: e for p, e in state.manifest.items() if p not in current}
    changes: list[Change] = []
    for path, doc in sorted(current.items()):
        entry = state.manifest.get(path)
        if entry is None:
            twin = next(
                (
                    p
                    for p, e in sorted(gone.items())
                    if e.body_hash == doc.body_hash and e.doc_id == doc.doc_id
                ),
                None,
            )
            if twin is not None:
                changes.append(Change(MOVED, path, doc.doc_id, old_path=twin))
                del gone[twin]
            else:
                changes.append(Change(ADDED, path, doc.doc_id))
        elif entry.body_hash != doc.body_hash:
            changes.append(Change(CHANGED, path, doc.doc_id))
        elif entry.meta_hash != doc.meta_hash:
            changes.append(Change(METADATA_ONLY, path, doc.doc_id))
        else:
            changes.append(Change(UNCHANGED, path, doc.doc_id))
    changes += [Change(REMOVED, p, e.doc_id) for p, e in sorted(gone.items())]
    return sorted(changes, key=lambda c: (_ORDER[c.kind], c.path))


def format_plan(changes: list[Change]) -> str:
    lines = [
        f"{c.kind:14} {c.path}" + (f"  (from {c.old_path})" if c.old_path else "") for c in changes
    ]
    counts = ", ".join(f"{k}={sum(c.kind == k for c in changes)}" for k in KINDS)
    return "\n".join([*lines, counts])


def _drop(state: IndexState, path: str) -> None:
    state.chunks = [c for c in state.chunks if c.path != path]
    state.manifest.pop(path, None)


def _add(state: IndexState, doc: Document, stamp: str) -> None:
    state.chunks += chunk_document(doc, indexed_at=stamp)
    state.manifest[doc.path] = Entry(doc.doc_id, doc.version, doc.body_hash, doc.meta_hash, stamp)


def _refresh_meta(state: IndexState, doc: Document, old_path: str) -> None:
    """Update the attributes of the chunks without re-chunking the body."""
    entry = state.manifest.pop(old_path)
    entry.meta_hash, entry.doc_id, entry.version = doc.meta_hash, doc.doc_id, doc.version
    state.manifest[doc.path] = entry
    refreshed = []
    for c in state.chunks:
        if c.path == old_path:
            c = Chunk(
                c.chunk_id, doc.path, doc.doc_id, doc.version, doc.title, doc.status,
                doc.allowed_departments, c.text, c.indexed_at,
            )  # fmt: skip
        refreshed.append(c)
    state.chunks = refreshed


def apply(
    source_dir: Path | str,
    index_file: Path,
    *,
    changes: list[Change] | None = None,
    now: datetime | None = None,
    rng: random.Random | None = None,
) -> list[Change]:
    """Apply the changes (the plan, if not given). Returns the changes that were applied.

    The state is saved after each change. The `ingest` fault point is checked before each
    change; a failure there stops `apply` with the earlier changes already saved.
    """
    state = IndexState.load(index_file)
    changes = plan(source_dir, state) if changes is None else changes
    docs = {d.path: d for d in load_documents(source_dir)}
    stamp = (now or datetime.now(UTC)).isoformat(timespec="seconds")
    applied: list[Change] = []
    for change in changes:
        if change.kind == UNCHANGED:
            continue
        faults.inject(faults.POINT_INGEST, rng=rng)
        if change.kind == REMOVED:
            _drop(state, change.path)
        elif change.kind == MOVED:
            assert change.old_path is not None
            _refresh_meta(state, docs[change.path], change.old_path)
        elif change.kind == METADATA_ONLY:
            _refresh_meta(state, docs[change.path], change.path)
        else:  # ADDED, CHANGED
            _drop(state, change.path)
            _add(state, docs[change.path], stamp)
        state.save(index_file)
        applied.append(change)
    return applied
