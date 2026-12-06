"""T-47: measure the lag from a Cloud Storage upload to the retrieval seeing the new content. Results: ../results/t47_lag.json."""
import sys, json, time, re; sys.path.insert(0, '.')
import rag_engine as R
from google.cloud import storage
b = storage.Client(project=R.P).bucket(R.BUCKET)
c = R.corpus()
def retrieve_text(q):
    ctx = R.rag.retrieval_query(rag_resources=[R.rag.RagResource(rag_corpus=c.name)], text=q,
                                rag_retrieval_config=R.rag.RagRetrievalConfig(top_k=5)).contexts.contexts
    return " ".join(x.text for x in ctx)
log = []
cur = "12,000"
for rnd, new in enumerate(["13,000", "14,000", "15,000"], 1):
    blob = b.blob("rag/lodging.md")
    text = blob.download_as_text().replace(cur, new)
    blob.upload_from_string(text, content_type="text/plain")
    t0 = time.time(); seen = None
    while time.time() - t0 < 240:
        if new in retrieve_text("宿泊費の上限を教えて") and cur not in retrieve_text("宿泊費の上限を教えて").split("宿泊費")[0:1][0] + "":
            seen = round(time.time() - t0, 1); break
        time.sleep(2)
    row = {"round": rnd, "from": cur, "to": new, "lag_seconds": seen, "at": time.strftime("%T")}
    log.append(row); print(json.dumps(row), flush=True); cur = new
# deletion: delete the entertainment file, then trigger an import with another upload
b.blob("rag/entertainment.md").delete(); time.sleep(5)
blob = b.blob("rag/lodging.md"); blob.upload_from_string(blob.download_as_text().replace(cur, "16,000"), content_type="text/plain")
time.sleep(60)
t = retrieve_text("社外の取引先との会食の上限は？")
row = {"round": "delete", "entertainment_still_retrieved": "8,000" in t, "files": [f[0] for f in R.files(c)], "at": time.strftime("%T")}
log.append(row); print(json.dumps(row, ensure_ascii=False), flush=True)
json.dump(log, open("../results/t47_lag.json", "w"), ensure_ascii=False, indent=1)
