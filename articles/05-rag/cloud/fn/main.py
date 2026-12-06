"""Cloud Run function (gen2): on a Cloud Storage event, re-import the rag/ prefix into the RAG corpus.

The re-import skips unchanged files (T-46), so one handler serves every event type.
"""
import logging, os, time
import functions_framework
import vertexai
from vertexai import rag

PROJECT = os.environ["PROJECT_ID"]  # set by the deploy; Cloud Run functions do not set GOOGLE_CLOUD_PROJECT
BUCKET = os.environ["DOCS_BUCKET"]
CORPUS = os.environ.get("CORPUS_NAME", "policy-docs-a05")
vertexai.init(project=PROJECT, location="us-central1")


@functions_framework.cloud_event
def on_change(event):
    data = event.data
    name = data.get("name", "")
    t0 = time.time()
    logging.warning("event type=%s object=%s", event["type"], name)
    if not name.startswith("rag/"):
        return
    corpus = next(c for c in rag.list_corpora() if c.display_name == CORPUS)
    r = rag.import_files(corpus.name, [f"gs://{BUCKET}/rag/"])
    logging.warning("imported=%s skipped=%s failed=%s seconds=%.1f", r.imported_rag_files_count,
                    getattr(r, "skipped_rag_files_count", None), r.failed_rag_files_count, time.time() - t0)
