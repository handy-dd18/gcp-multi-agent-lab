"""Re-measurement 1: attribute filter on allowed_departments (new data store policy-docs-a05b). Run with SUFFIX=a05b."""
import sys, json, time, shutil, tempfile, datetime
sys.path.insert(0, '.')
import vais
OUT = "../results/recheck/filter.json"
log = []
def jst(): return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime("%H:%M:%S")
def rec(tag, **kw):
    kw = {"tag": tag, "t_jst": jst(), **kw}; log.append(kw); print(json.dumps(kw, ensure_ascii=False)[:400], flush=True)
    json.dump(log, open(OUT, "w"), ensure_ascii=False, indent=1)
Q = "領収書の提出は何円からですか"
FLT = 'allowed_departments: ANY("all", "sales")'   # a sales user may read "all" and "sales"
def try_search(tag, flt):
    try:
        rec(tag, filter=flt, results=[r["id"] for r in vais.search(Q, 5, flt)])
    except SystemExit as e:
        rec(tag, filter=flt, error=str(e)[:400])

tmp = tempfile.mkdtemp(); shutil.copytree(vais.SRC, tmp, dirs_exist_ok=True)
r = vais.do_import(vais.upload(tmp), "INCREMENTAL"); rec("baseline_import", seconds=r["seconds"], counts=r["response"] or r["metadata"], error=r["error"])
rec("schema_default", schema=vais.call("GET", f"{vais.API}/{vais.DS}/schemas/default_schema").get("jsonSchema"))
try_search("filter_default_schema", FLT)
sch = {"type": "object", "properties": {"allowed_departments": {"type": "array", "items": {"type": "string", "indexable": True, "retrievable": True}}}}
op = vais.call("PATCH", f"{vais.API}/{vais.DS}/schemas/default_schema", json={"structSchema": sch, "jsonSchema": json.dumps(sch)})
rec("schema_patch_started", op=op.get("name"))
t0 = time.time()
while True:   # wait for the schema operation, then probe the filter every 10 s (max 10 min)
    try:
        res = [r["id"] for r in vais.search(Q, 5, FLT)]; rec("filter_after_schema", seconds=round(time.time()-t0), results=res); break
    except SystemExit as e:
        if time.time() - t0 > 600: rec("filter_after_schema", error=str(e)[:400]); break
        time.sleep(10)
# C-3: change the attribute of receipts from all to exec, upload, search BEFORE import, import INCREMENTAL, search AFTER
p = f"{tmp}/receipts.md"; t = open(p, encoding="utf-8").read().replace("allowed_departments: [all]", "allowed_departments: [exec]", 1); open(p, "w", encoding="utf-8").write(t)
vais.upload(tmp)
try_search("c3_filter_before_import", FLT)
r = vais.do_import(f"gs://{vais.BUCKET}/docs/docs.jsonl", "INCREMENTAL"); rec("c3_import", seconds=r["seconds"], error=r["error"])
try_search("c3_filter_after_import", FLT)
try_search("c3_nofilter_after_import", None)
shutil.rmtree(tmp)
