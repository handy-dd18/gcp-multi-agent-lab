"""Choose the retrieval backend from the environment (REQ-RAG-03)."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from functools import cache
from pathlib import Path

from .chunking import chunk_document
from .documents import DEFAULT_DOCS_DIR, load_documents
from .retriever import LocalRetriever, Retriever

RETRIEVER_BACKEND_ENV = "RETRIEVER_BACKEND"
RAG_SOURCE_DIR_ENV = "RAG_SOURCE_DIR"
BACKENDS = ("legacy", "local", "vertex_search", "rag_engine")


class RetrieverConfigError(ValueError):
    pass


def retriever_backend() -> str:
    value = os.environ.get(RETRIEVER_BACKEND_ENV, "legacy")
    if value not in BACKENDS:
        raise RetrieverConfigError(f"{RETRIEVER_BACKEND_ENV} must be one of {BACKENDS}: {value}")
    return value


@cache
def _build_local(source_dir: str) -> LocalRetriever:
    stamp = datetime.now(UTC).isoformat(timespec="seconds")
    chunks = []
    for doc in load_documents(source_dir):
        chunks.extend(chunk_document(doc, indexed_at=stamp))
    return LocalRetriever(chunks)


def get_retriever() -> Retriever:
    backend = retriever_backend()
    if backend == "local":
        return _build_local(os.environ.get(RAG_SOURCE_DIR_ENV) or str(Path(DEFAULT_DOCS_DIR)))
    raise RetrieverConfigError(f"{backend} は未実装（T-45、T-46）")
