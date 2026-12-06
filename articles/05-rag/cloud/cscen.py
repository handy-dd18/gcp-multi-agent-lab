"""T-45 C-1..C-5 on Vertex AI Search (standard edition). Writes ../results/vais/c_run.json."""
import sys, json, time, shutil, tempfile, pathlib; sys.path.insert(0, '.')
import vais
Q = {"lodging": "宿泊費の上限を教えて", "ent": "社外の取引先との会食の上限は？", "rec": "領収書の提出は何円からですか"}
log = []

def snap(tag, key, doc_ids=()):
    top = vais.search(Q[key], 3)
    meta = {}
    for d in doc_ids:
        try:
            r = vais.call("GET", f"{vais.API}/{vais.DS}/branches/0/documents/{d}")
            meta[d] = {"allowed": r.get("structData", {}).get("allowed_departments"), "uri": r.get("content", {}).get("uri", "").split("/", 3)[-1], "indexTime": r.get("indexTime")}
        except SystemExit as e:
            meta[d] = "ERR " + str(e)[:60]
    row = {"tag": tag, "q": Q[key], "top": [(x["id"], x["text"][:70]) for x in top], "meta": meta,
           "n_docs": len(vais.docs()), "t": time.strftime("%T")}
    log.append(row); print(json.dumps(row, ensure_ascii=False)[:420], flush=True)

def imp(tag, work, mode):
    r = vais.do_import(vais.upload(work), mode)
    row = {"tag": tag, "mode": mode, "seconds": r["seconds"], "error": r["error"], "counts": {k: v for k, v in r["metadata"].items() if "ount" in k}}
    log.append(row); print(json.dumps(row, ensure_ascii=False), flush=True)

work = pathlib.Path(tempfile.mkdtemp(prefix="a05-src-")); shutil.copytree(vais.SRC, work, dirs_exist_ok=True)
sub = lambda n, a, b: (work / n).write_text((work / n).read_text(encoding="utf-8").replace(a, b), encoding="utf-8")

# C-5 unchanged: re-import without any change
snap("C5@before", "lodging", ["lodging-v1"]); imp("C5-reimport", work, "INCREMENTAL"); snap("C5@after", "lodging", ["lodging-v1"])
# C-1 changed
sub("lodging.md", "12,000", "13,000"); snap("C1@between", "lodging", ["lodging-v1"])
imp("C1-incremental", work, "INCREMENTAL"); snap("C1@after", "lodging", ["lodging-v1"])
time.sleep(60); snap("C1@after+60s", "lodging", ["lodging-v1"])
# C-2 removed
(work / "entertainment.md").unlink(); snap("C2@between", "ent", ["entertainment-v1"])
imp("C2-incremental", work, "INCREMENTAL"); snap("C2@after_incremental", "ent", ["entertainment-v1"])
imp("C2-full", work, "FULL"); snap("C2@after_full", "ent", ["entertainment-v1"])
# C-3 metadata only
sub("receipts.md", "allowed_departments: [all]", "allowed_departments: [exec]"); snap("C3@between", "rec", ["receipts-v1"])
imp("C3-incremental", work, "INCREMENTAL"); snap("C3@after_incremental", "rec", ["receipts-v1"])
# C-4 moved
(work / "archive").mkdir(); shutil.move(work / "deadline.md", work / "archive" / "deadline.md"); snap("C4@between", "rec", ["deadline-v1"])
imp("C4-incremental", work, "INCREMENTAL"); snap("C4@after", "rec", ["deadline-v1"])
json.dump(log, open("../results/vais/c_run.json", "w"), ensure_ascii=False, indent=1)
print("done")
