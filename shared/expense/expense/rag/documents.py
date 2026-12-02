"""Source documents with a front matter block (REQ-RAG-02).

A document is a Markdown file that starts with a `---` block of attributes.
The attributes decide what the document is (`doc_id`, `version`, `status`) and
who may read it (`allowed_departments`). They are part of what ingestion
tracks, because a change to them alone must reach the index (REQ-RAG-06).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import yaml

DEFAULT_DOCS_DIR = Path(__file__).resolve().parent.parent / "data" / "policy_docs"
USERS_FILE = Path(__file__).resolve().parent.parent / "data" / "users.json"
ALL_DEPARTMENTS = "all"
_REQUIRED = ("doc_id", "title", "version", "status", "allowed_departments", "updated")


class DocumentError(ValueError):
    """A source file that cannot be read as a document."""


@dataclass(frozen=True)
class Document:
    path: str  # relative to the source directory, with `/`
    doc_id: str
    title: str
    version: int
    status: str  # current | superseded
    allowed_departments: tuple[str, ...]
    updated: str
    body: str

    @property
    def body_hash(self) -> str:
        return hashlib.sha256(self.body.encode("utf-8")).hexdigest()

    @property
    def meta_hash(self) -> str:
        meta = {
            "doc_id": self.doc_id,
            "title": self.title,
            "version": self.version,
            "status": self.status,
            "allowed_departments": sorted(self.allowed_departments),
            "updated": self.updated,
        }
        text = json.dumps(meta, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def readable_by(self, department: str | None) -> bool:
        """True if a user of `department` may read this document.

        An unknown department (None) reads only documents open to everyone.
        """
        if ALL_DEPARTMENTS in self.allowed_departments:
            return True
        return department is not None and department in self.allowed_departments


def parse_document(path: str, text: str) -> Document:
    if not text.startswith("---\n"):
        raise DocumentError(f"{path}: front matter がない")
    head, sep, body = text[4:].partition("\n---\n")
    if not sep:
        raise DocumentError(f"{path}: front matter が閉じていない")
    meta = yaml.safe_load(head)
    if not isinstance(meta, dict):
        raise DocumentError(f"{path}: front matter が辞書ではない")
    missing = [key for key in _REQUIRED if key not in meta]
    if missing:
        raise DocumentError(f"{path}: 属性が足りない: {', '.join(missing)}")
    departments = meta["allowed_departments"]
    if not isinstance(departments, list) or not departments:
        raise DocumentError(f"{path}: allowed_departments は空でない一覧")
    return Document(
        path=path,
        doc_id=str(meta["doc_id"]),
        title=str(meta["title"]),
        version=int(meta["version"]),
        status=str(meta["status"]),
        allowed_departments=tuple(str(d) for d in departments),
        updated=str(meta["updated"]),
        body=body.strip() + "\n",
    )


def load_documents(source_dir: Path | str = DEFAULT_DOCS_DIR) -> list[Document]:
    root = Path(source_dir)
    docs = [
        parse_document(p.relative_to(root).as_posix(), p.read_text(encoding="utf-8"))
        for p in sorted(root.rglob("*.md"))
    ]
    seen: dict[tuple[str, int], str] = {}
    for doc in docs:
        key = (doc.doc_id, doc.version)
        if key in seen:
            raise DocumentError(f"{doc.path}: {seen[key]} と doc_id、version が重複")
        seen[key] = doc.path
    return docs


def department_of(user_id: str | None, users_file: Path = USERS_FILE) -> str | None:
    """The department of `user_id`, or None if unknown (REQ-RAG-04)."""
    if user_id is None:
        return None
    for row in json.loads(users_file.read_text(encoding="utf-8")):
        if row["user_id"] == user_id:
            return str(row["department"])
    return None
