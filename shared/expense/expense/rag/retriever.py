"""Retrieval behind one interface (REQ-RAG-03). `local` is deterministic and free.

`local` scores a chunk by the character bigrams it shares with the query, weighted by how rare
each bigram is. It does not understand meaning, and it does not prefer a current version over a
superseded one: a superseded file left in the index is retrieved like any other (design 15.4).
Access control is applied here, before ranking (REQ-RAG-04).
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Protocol

from .chunking import Chunk
from .documents import ALL_DEPARTMENTS

MIN_SHARED_BIGRAMS = 2
MIN_SCORE = 2.5
_NOISE = re.compile(r"[\s、。，．,.()（）「」『』:：;；|\-#*？?！!]")


@dataclass(frozen=True)
class Hit:
    chunk_id: str
    doc_id: str
    version: int
    title: str
    status: str
    text: str
    score: float
    indexed_at: str


class Retriever(Protocol):
    def search(self, query: str, *, department: str | None, limit: int = 3) -> list[Hit]: ...


class RetrieverError(RuntimeError):
    """A retrieval backend failed (as opposed to finding nothing)."""


def bigrams(text: str) -> set[str]:
    compact = _NOISE.sub("", text)
    return {compact[i : i + 2] for i in range(len(compact) - 1)}


def _readable(chunk: Chunk, department: str | None) -> bool:
    if ALL_DEPARTMENTS in chunk.allowed_departments:
        return True
    return department is not None and department in chunk.allowed_departments


class LocalRetriever:
    def __init__(self, chunks: list[Chunk]) -> None:
        self.chunks = list(chunks)
        self._grams = [bigrams(c.text) for c in self.chunks]
        df: Counter[str] = Counter()
        for grams in self._grams:
            df.update(grams)
        total = max(len(self.chunks), 1)
        self._idf = {g: math.log(1 + total / n) for g, n in df.items()}

    def search(self, query: str, *, department: str | None, limit: int = 3) -> list[Hit]:
        wanted = bigrams(query)
        scored = []
        for chunk, grams in zip(self.chunks, self._grams, strict=True):
            if not _readable(chunk, department):
                continue  # removed before ranking, so it never reaches the model
            shared = wanted & grams
            score = sum(self._idf[g] for g in shared)
            if len(shared) >= MIN_SHARED_BIGRAMS and score >= MIN_SCORE:
                scored.append((-score, chunk.doc_id, chunk.version, chunk.chunk_id, chunk))
        scored.sort(key=lambda item: item[:4])
        return [
            Hit(
                chunk.chunk_id,
                chunk.doc_id,
                chunk.version,
                chunk.title,
                chunk.status,
                chunk.text,
                round(-neg, 3),
                chunk.indexed_at,
            )
            for neg, _, _, _, chunk in scored[:limit]
        ]
