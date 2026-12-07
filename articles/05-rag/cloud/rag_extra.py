"""RAG Engine: metadata filter, delete_file, and why the first event-driven import re-imported 9 files.
Run with SUFFIX=a05d. The corpus is always deleted at the end. Results: ../results/recheck/rag_extra.json"""
import sys, json, time, datetime, re
sys.path.insert(0, '.')
import rag_engine as R
from vertexai import rag
OUT = "../results/recheck/rag_extra.json"; log = []
API = f"https://{R.LOC}-aiplatform.googleapis.com/v1beta1/"
def jst(): return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime("%H:%M:%S")
def rec(tag, **kw):
    kw = {"tag": tag, "t_jst": jst(), **kw}
    s = re.sub(r"projects/[^/\"']+", "projects/<p>", json.dumps(kw, ensure_ascii=False, default=str)).replace(R.P, "<p>")
    log.append(json.loads(s)); print(s[:260], flush=True); json.dump(log, open(OUT, "w"), ensure_ascii=False, indent=1)
def http(method, url, **kw):
    r = R._S.request(method, url, **kw); return r.status_code, (r.json() if r.text.startswith("{") else r.text)
def vs(kind, parent=None):
    return http("GET", f"https://vectorsearch.googleapis.com/v1/{parent or f'projects/{R.P}/locations/{R.LOC}'}/{kind}")
def names(flt=None, q="", k=10):
    body = {"vertexRagStore": {"ragResources": [{"ragCorpus": c.name}]}, "query": {"text": q, "ragRetrievalConfig": {"topK": k}}}
    if flt: body["query"]["ragRetrievalConfig"]["filter"] = {"metadataFilter": flt}
    code, r = http("POST", f"{API}projects/{R.P}/locations/{R.LOC}:retrieveContexts", json=body)
    if code >= 400: return f"HTTP {code}: {r.get('error', {}).get('message', '')[:200]}"
    return [x["sourceDisplayName"] for x in r.get("contexts", {}).get("contexts", [])]
def imp(tag, cfg):
    kw = {"transformation_config": rag.TransformationConfig(chunking_config=rag.ChunkingConfig(chunk_size=256, chunk_overlap=32))} if cfg else {}
    t0 = time.time(); r = rag.import_files(c.name, [uri], **kw)
    rec(tag, chunk_config="256/32" if cfg else "none", seconds=round(time.time() - t0, 1), imported=r.imported_rag_files_count, skipped=r.skipped_rag_files_count, failed=r.failed_rag_files_count)

assert "serverless" in R.config().get("ragManagedDbConfig", {}), "shared RAG mode is not serverless; do not change it"
assert R.corpus() is None
uri = R.sync_prefix()
c = None
try:
    c = R.create_corpus(); rec("corpus_created")
    code, cols = vs("collections"); mine = cols.get("collections", []) if code == 200 else []
    idx = []
    for col in mine: idx += vs("indexes", col["name"])[1].get("indexes", [])
    rec("ann_index_check", http=code, collections=len(mine), indexes=len(idx))
    if code != 200 or idx: raise SystemExit("ANN index present or cannot check; stop")
    # 3: why were all 9 files imported again by the function
    imp("import1", True); imp("import2_same", True); imp("import3_noconfig", False); imp("import4_noconfig", False); imp("import5_config", True)
    files = {f.display_name: f.name for f in rag.list_files(c.name)}; rec("files", n=len(files))
    # 2: metadata filter
    code, r = http("POST", f"{API}{c.name}/ragDataSchemas?ragDataSchemaId=dept", json={"key": "dept", "schemaDetails": {"type": "STRING"}})
    rec("schema_create", http=code, body=str(r)[:300])
    def setmeta(fname, val):
        return http("POST", f"{API}{files[fname]}/ragMetadata?ragMetadataId=dept", json={"userSpecifiedMetadata": {"key": "dept", "value": {"strValue": val}}})
    res = [setmeta(n, "exec" if n == "exec_travel.md" else "all") for n in files]
    rec("metadata_set", codes=sorted({x[0] for x in res}), sample=str(res[0][1])[:300])
    time.sleep(30)
    Q = "役員の出張でグリーン車は使えますか"
    rec("nofilter", results=names(q=Q))
    good = None
    for flt in ['dept == "all"', 'dept = "all"', 'doc.metadata.dept == "all"', 'metadata.dept == "all"']:
        out = names(flt, Q); rec("filter_try", filter=flt, results=out)
        if isinstance(out, list) and out and "exec_travel.md" not in out and good is None: good = flt
    rec("filter_syntax", works=good)
    if good:
        Q2 = "領収書の提出は何円からですか"
        rec("before_change", results=names(good, Q2))
        code, r = http("PATCH", f"{API}{files['receipts.md']}/ragMetadata/dept", json={"userSpecifiedMetadata": {"key": "dept", "value": {"strValue": "exec"}}})
        rec("metadata_change", http=code, body=str(r)[:200])
        for i in range(6):
            out = names(good, Q2); rec("after_change", i=i, receipts_returned="receipts.md" in out, results=out); time.sleep(10)
    # 1: delete the file from the corpus (and from Cloud Storage), then search repeatedly
    Q3 = "社外の取引先との会食の上限は？"
    rec("before_delete", results=names(q=Q3))
    R.storage.Client(project=R.P).bucket(R.BUCKET).blob("rag/entertainment.md").delete()
    t0 = time.time(); rag.delete_file(files["entertainment.md"]); rec("delete_file_done", seconds=round(time.time() - t0, 1), files=len(list(rag.list_files(c.name))))
    t0 = time.time(); hits = []; n = 0
    while time.time() - t0 < 300:
        out = names(q=Q3); n += 1
        if "entertainment.md" in out: hits.append(round(time.time() - t0, 1))
        time.sleep(3 if time.time() - t0 < 60 else 20)
    rec("after_delete", searches=n, seconds=round(time.time() - t0), hits=hits, last=names(q=Q3))
finally:
    if c is not None:
        rag.delete_corpus(c.name, ); time.sleep(10)
    rec("cleanup", corpora=[x.display_name for x in rag.list_corpora()], collections=len(vs("collections")[1].get("collections", [])))
