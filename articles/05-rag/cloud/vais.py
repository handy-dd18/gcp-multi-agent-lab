"""Vertex AI Search (data store, GCS source) helper for T-45.

Usage: python vais.py upload|import MODE|docs|search QUERY|delete-doc ID
Project ID comes from GOOGLE_CLOUD_PROJECT (never written to the repo).
Source documents: ../../../shared/expense/expense/data/policy_docs
"""
import json, os, sys, time, hashlib
from pathlib import Path
import google.auth
from google.auth.transport.requests import AuthorizedSession
import yaml

P = os.environ["GOOGLE_CLOUD_PROJECT"]
SUF = os.environ.get("SUFFIX", "a05")
BUCKET = f"{P}-rag-docs-{SUF}"
DS = f"projects/{P}/locations/global/collections/default_collection/dataStores/policy-docs-{SUF}"
API = "https://discoveryengine.googleapis.com/v1"
SRC = Path(__file__).resolve().parents[3] / "shared/expense/expense/data/policy_docs"
cred, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
S = AuthorizedSession(cred); S.headers["x-goog-user-project"] = P


def call(method, url, **kw):
    r = S.request(method, url, **kw)
    if r.status_code >= 400:
        raise SystemExit(f"{r.status_code} {r.text[:400]}")
    return r.json() if r.text else {}


def front(path):
    t = path.read_text(encoding="utf-8")
    meta = yaml.safe_load(t.split("---")[1])
    return meta


def upload(src=None, prefix="docs/", jsonl_name="docs.jsonl"):
    """Mirror the md files under src to gs://bucket/prefix (also deleting blobs that are gone) and write a jsonl."""
    from google.cloud import storage
    src = Path(src or SRC)
    b = storage.Client(project=P).bucket(BUCKET)
    keep, lines = {prefix + jsonl_name}, []
    for f in sorted(src.rglob("*.md")):
        rel = f.relative_to(src).as_posix()
        m = front(f)
        blob = b.blob(prefix + rel)
        keep.add(blob.name)
        if not blob.exists() or blob.download_as_text() != f.read_text(encoding="utf-8"):
            blob.upload_from_filename(str(f), content_type="text/plain")
        sd = {k: (v if isinstance(v, (int, str)) else list(v)) for k, v in m.items() if k != "updated"}
        sd["updated"] = str(m["updated"])
        lines.append(json.dumps({"id": f"{m['doc_id']}-v{m['version']}", "structData": sd,
                                 "content": {"mimeType": "text/plain", "uri": f"gs://{BUCKET}/{blob.name}"}}, ensure_ascii=False))
    for old in list(b.list_blobs(prefix=prefix)):
        if old.name not in keep:
            old.delete()
    b.blob(prefix + jsonl_name).upload_from_string("\n".join(lines), content_type="application/json")
    return f"gs://{BUCKET}/{prefix}{jsonl_name}"


def do_import(uri, mode):
    t0 = time.time()
    op = call("POST", f"{API}/{DS}/branches/0/documents:import",
              json={"gcsSource": {"inputUris": [uri], "dataSchema": "document"}, "reconciliationMode": mode})
    name = op["name"]
    while True:
        o = call("GET", f"{API}/{name}")
        if o.get("done"):
            break
        time.sleep(3)
    res = {"seconds": round(time.time() - t0, 1), "metadata": o.get("metadata", {}), "error": o.get("error"),
           "response": o.get("response", {})}
    return res


def docs():
    out, tok = [], None
    while True:
        r = call("GET", f"{API}/{DS}/branches/0/documents", params={"pageSize": 100, **({"pageToken": tok} if tok else {})})
        out += r.get("documents", [])
        tok = r.get("nextPageToken")
        if not tok:
            return out


def search(q, n=3, flt=None):
    body = {"query": q, "pageSize": n, "contentSearchSpec": {"snippetSpec": {"returnSnippet": True}}}
    if flt:
        body["filter"] = flt
    r = call("POST", f"{API}/{DS}/servingConfigs/default_search:search", json=body)
    out = []
    for x in r.get("results", []):
        d = x["document"]; dsd = d.get("derivedStructData", {})
        text = " ".join([a.get("content", "") for a in dsd.get("extractive_answers", [])] +
                        [a.get("snippet", "") for a in dsd.get("snippets", [])])
        out.append({"id": d["id"], "version": d.get("structData", {}).get("version"), "text": text})
    return out
