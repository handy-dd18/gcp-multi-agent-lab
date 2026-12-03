"""Fixed-length chunking, like the default of managed RAG services (design 15.4).

A chunk is cut by length, not by meaning. A value that sits away from its heading (the table in
`long_rules`) can end up in a chunk without the heading, or be split across two chunks. That is
the point of the trap (REQ-RAG-02).
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from .documents import Document

CHUNK_SIZE = 200
CHUNK_OVERLAP = 20


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    path: str
    doc_id: str
    version: int
    title: str
    status: str
    allowed_departments: tuple[str, ...]
    text: str
    indexed_at: str = ""

    def stamped(self, indexed_at: str) -> Chunk:
        return replace(self, indexed_at=indexed_at)


def chunk_document(
    doc: Document, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP, indexed_at: str = ""
) -> list[Chunk]:
    if not 0 <= overlap < size:
        raise ValueError("overlap must be smaller than size")
    chunks = []
    step = size - overlap
    start = 0
    while start < len(doc.body):
        text = doc.body[start : start + size].strip()
        if text:
            chunks.append(
                Chunk(
                    chunk_id=f"{doc.doc_id}-v{doc.version}-{len(chunks)}",
                    path=doc.path,
                    doc_id=doc.doc_id,
                    version=doc.version,
                    title=doc.title,
                    status=doc.status,
                    allowed_departments=doc.allowed_departments,
                    text=text,
                    indexed_at=indexed_at,
                )
            )
        if start + size >= len(doc.body):
            break
        start += step
    return chunks
