"""T-46 baseline + C-1..C-5 on RAG Engine (Serverless). Writes ../results/rag_c_run.json."""
import sys, json, time, shutil, tempfile, pathlib, re; sys.path.insert(0, '.')
import rag_engine as R
log = []
Q = {"lodging": "宿泊費の上限を教えて", "ent": "社外の取引先との会食の上限は？", "rec": "領収書の提出は何円からですか"}

def rec(row): log.append(row); print(json.dumps(row, ensure_ascii=False)[:480], flush=True)

def snap(tag, c, key, pat=None):
    ctx = R.rag.retrieval_query(rag_resources=[R.rag.RagResource(rag_corpus=c.name)], text=Q[key],
                                rag_retrieval_config=R.rag.RagRetrievalConfig(top_k=5)).contexts.contexts
    rec({"tag": tag, "t": time.strftime("%T"), "files": R.files(c),
         "top": [(x.source_display_name, round(x.score or 0, 3), re.findall(pat, x.text) if pat else x.text[:40]) for x in ctx]})

def imp(tag, c, work):
    uri = R.sync_prefix(work); r = R.import_dir(c, uri); rec({"tag": tag, **r})

c = R.corpus() or R.create_corpus()
rec({"tag": "corpus", "name": c.display_name, "config": R.config()})
work = pathlib.Path(tempfile.mkdtemp(prefix="a05r-")); shutil.copytree(R.SRC, work, dirs_exist_ok=True)
sub = lambda n, a, b: (work / n).write_text((work / n).read_text(encoding="utf-8").replace(a, b), encoding="utf-8")
imp("baseline", c, work); snap("baseline", c, "lodging", r"1[23],000")
imp("C5-reimport-unchanged", c, work)
sub("lodging.md", "12,000", "13,000"); snap("C1@between", c, "lodging", r"1[23],000")
imp("C1-reimport", c, work); snap("C1@after", c, "lodging", r"1[23],000")
(work / "entertainment.md").unlink(); snap("C2@between", c, "ent", r"8,000|1,500")
imp("C2-reimport", c, work); snap("C2@after", c, "ent", r"8,000|1,500")
sub("receipts.md", "allowed_departments: [all]", "allowed_departments: [exec]"); snap("C3@between", c, "rec", r"allowed_departments: \[\w+\]")
imp("C3-reimport", c, work); snap("C3@after", c, "rec", r"allowed_departments: \[\w+\]")
(work / "archive").mkdir(); shutil.move(work / "deadline.md", work / "archive" / "deadline.md"); snap("C4@between", c, "rec")
imp("C4-reimport", c, work); snap("C4@after", c, "rec")
json.dump(log, open("../results/rag_c_run.json", "w"), ensure_ascii=False, indent=1); print("done")
