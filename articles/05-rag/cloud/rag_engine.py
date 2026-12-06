"""RAG Engine (Spanner Basic) helper for T-46. The project ID comes from GOOGLE_CLOUD_PROJECT.

Functions: create_corpus, upload_prefix, import_dir, files, retrieve, delete_corpus, unprovision, config.
Corpus name carries the article number (policy-docs-a05).
"""
import os, time
from pathlib import Path
import vertexai
from vertexai import rag
from google.cloud import storage
import google.auth
from google.auth.transport.requests import AuthorizedSession

P = os.environ["GOOGLE_CLOUD_PROJECT"]
LOC = "us-central1"
BUCKET = f"{P}-rag-docs-{os.environ.get('SUFFIX', 'a05')}"
CORPUS_NAME = f"policy-docs-{os.environ.get('SUFFIX', 'a05')}"
SRC = Path(__file__).resolve().parents[3] / "shared/expense/expense/data/policy_docs"
vertexai.init(project=P, location=LOC)
_cred, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
_S = AuthorizedSession(_cred); _S.headers["x-goog-user-project"] = P
_CFG = f"https://{LOC}-aiplatform.googleapis.com/v1beta1/projects/{P}/locations/{LOC}/ragEngineConfig"


def config():
    return _S.get(_CFG).json()


def unprovision():
    r = _S.patch(_CFG, json={"name": f"projects/{P}/locations/{LOC}/ragEngineConfig",
                             "ragManagedDbConfig": {"unprovisioned": {}}})
    return r.status_code, r.text[:300]


def serverless():
    r = _S.patch(_CFG, json={"ragManagedDbConfig": {"serverless": {}}})
    return r.status_code, r.text[:200]


def create_corpus():
    cfg = rag.RagVectorDbConfig(rag_embedding_model_config=rag.RagEmbeddingModelConfig(
        vertex_prediction_endpoint=rag.VertexPredictionEndpoint(
            publisher_model="publishers/google/models/text-multilingual-embedding-002")))
    return rag.create_corpus(display_name=CORPUS_NAME, backend_config=cfg)


def corpus():
    for c in rag.list_corpora():
        if c.display_name == CORPUS_NAME:
            return c


def sync_prefix(src=None, prefix="rag/"):
    """Mirror the md files under src to gs://bucket/prefix, deleting blobs that are gone."""
    src = Path(src or SRC)
    b = storage.Client(project=P).bucket(BUCKET)
    keep = set()
    for f in sorted(src.rglob("*.md")):
        blob = b.blob(prefix + f.relative_to(src).as_posix())
        keep.add(blob.name)
        if not blob.exists() or blob.download_as_text() != f.read_text(encoding="utf-8"):
            blob.upload_from_filename(str(f), content_type="text/plain")
    for old in list(b.list_blobs(prefix=prefix)):
        if old.name not in keep:
            old.delete()
    return f"gs://{BUCKET}/{prefix}"


def import_dir(c, uri):
    t0 = time.time()
    r = rag.import_files(c.name, [uri], transformation_config=rag.TransformationConfig(
        chunking_config=rag.ChunkingConfig(chunk_size=256, chunk_overlap=32)))
    return {"seconds": round(time.time() - t0, 1), "imported": r.imported_rag_files_count,
            "skipped": getattr(r, "skipped_rag_files_count", None), "failed": r.failed_rag_files_count}


def files(c):
    return sorted((f.display_name, f.name.rsplit("/", 1)[-1]) for f in rag.list_files(c.name))


def retrieve(c, q, k=3):
    r = rag.retrieval_query(rag_resources=[rag.RagResource(rag_corpus=c.name)], text=q,
                            rag_retrieval_config=rag.RagRetrievalConfig(top_k=k))
    return [(x.source_display_name, round(x.score or 0, 3), x.text[:40]) for x in r.contexts.contexts]


def delete_corpus(c):
    rag.delete_corpus(c.name)
