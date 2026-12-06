"""Re-measurement 1 (C-3 with the attribute filter) and 2 (search lag after FULL). Run with SUFFIX=a05b. Appends to ../results/recheck/filter.json."""
import sys, json, time, shutil, tempfile, datetime, re
sys.path.insert(0, '.')
import vais
OUT = "../results/recheck/filter.json"
log = json.load(open(OUT))
log = [x for x in log if x["tag"] != "schema_patch_started"]
def jst(): return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime("%H:%M:%S")
def rec(tag, **kw):
    kw = {"tag": tag, "t_jst": jst(), **kw}; log.append(kw); print(json.dumps(kw, ensure_ascii=False)[:300], flush=True)
    json.dump(log, open(OUT, "w"), ensure_ascii=False, indent=1)
FLT = 'allowed_departments: ANY("all", "sales")'
def srch(tag, q, flt):
    rec(tag, q=q, filter=flt, results=[r["id"] for r in vais.search(q, 5, flt)])
tmp = tempfile.mkdtemp(); shutil.copytree(vais.SRC, tmp, dirs_exist_ok=True)
p = f"{tmp}/receipts.md"; _t = open(p, encoding="utf-8").read().replace("allowed_departments: [all]", "allowed_departments: [exec]", 1); open(p, "w", encoding="utf-8").write(_t)
vais.upload(tmp)
Q = "領収書の提出は何円からですか"
srch("c3_filter_before_import", Q, FLT)
r = vais.do_import(f"gs://{vais.BUCKET}/docs/docs.jsonl", "INCREMENTAL"); rec("c3_import", seconds=r["seconds"], error=r["error"])
srch("c3_filter_after_import", Q, FLT); srch("c3_nofilter_after_import", Q, None)
# FULL: remove entertainment, FULL import, poll the search every 3 s (cap 300 s)
import os; os.remove(f"{tmp}/entertainment.md"); vais.upload(tmp)
r = vais.do_import(f"gs://{vais.BUCKET}/docs/docs.jsonl", "FULL"); rec("full_import", seconds=r["seconds"], error=r["error"], n_docs=len(vais.docs()))
Q2 = "社外の取引先との会食の上限は？"; t0 = time.time(); first_gone = None
while time.time() - t0 < 300:
    ids = [x["id"] for x in vais.search(Q2, 5)]
    if "entertainment-v1" not in ids: first_gone = round(time.time() - t0, 1); break
    time.sleep(3)
rec("full_search_lag", seconds_after_import_done=first_gone, polled_until=round(time.time() - t0, 1), top=[x["id"] for x in vais.search(Q2, 5)])
shutil.rmtree(tmp)
