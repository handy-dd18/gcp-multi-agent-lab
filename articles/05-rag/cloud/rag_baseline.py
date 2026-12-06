import sys, json, time; sys.path.insert(0, '.')
import rag_engine as R
t0 = time.time()
c = R.corpus() or R.create_corpus()
t_create = round(time.time() - t0, 1)
uri = R.sync_prefix()
imp = R.import_dir(c, uri)
out = {"step": "rag_baseline", "corpus_create_seconds": t_create, "import": imp, "files": R.files(c),
       "config": R.config(), "taxi": R.retrieve(c, "タクシーは事前の承認なしで使えますか", 5)}
json.dump(out, open("../results/rag_baseline.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps(out, ensure_ascii=False)[:900])
