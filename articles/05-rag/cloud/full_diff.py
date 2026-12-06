"""Why did the search after FULL differ between two data stores? Run with SUFFIX=a05c."""
import sys, json, time, shutil, tempfile, datetime, os
sys.path.insert(0, '.')
import vais
OUT = "../results/recheck/full_diff.json"; log = []
Q = "社外の取引先との会食の上限は？"; ID = "entertainment-v1"
def jst(): return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime("%H:%M:%S")
def rec(**kw):
    kw = {"t_jst": jst(), **kw}; log.append(kw); print(json.dumps(kw, ensure_ascii=False), flush=True)
    json.dump(log, open(OUT, "w"), ensure_ascii=False, indent=1)
def hit(): return ID in [x["id"] for x in vais.search(Q, 5)]
def imp(src, mode):
    r = vais.do_import(vais.upload(src), mode); return r["seconds"], r["error"]
full = tempfile.mkdtemp(); shutil.copytree(vais.SRC, full, dirs_exist_ok=True)
gone = tempfile.mkdtemp(); shutil.copytree(vais.SRC, gone, dirs_exist_ok=True); os.remove(f"{gone}/entertainment.md")
for trial, proc in enumerate(["A", "B", "A", "B"], 1):
    s, e = imp(full, "INCREMENTAL"); t0 = time.time()
    while not hit() and time.time() - t0 < 600: time.sleep(3)
    rec(trial=trial, proc=proc, step="restore", import_seconds=s, error=e, searchable=hit(), n_docs=len(vais.docs()))
    if proc == "B":
        s, e = imp(gone, "INCREMENTAL"); rec(trial=trial, proc=proc, step="incremental", import_seconds=s, error=e, search_hit=hit(), n_docs=len(vais.docs()))
    s, e = imp(gone, "FULL"); t0 = time.time()
    first = hit()
    rec(trial=trial, proc=proc, step="full", import_seconds=s, error=e, hit_right_after=first, n_docs=len(vais.docs()))
    last_hit = 0.0 if first else None; absent = 0
    while time.time() - t0 < 600 and absent < 20:   # stop after 20 consecutive misses (about 60 s)
        time.sleep(3)
        if hit(): last_hit = round(time.time() - t0, 1); absent = 0
        else: absent += 1
    rec(trial=trial, proc=proc, step="poll", last_hit_seconds_after_import=last_hit, polled_seconds=round(time.time() - t0), still_hit=hit())
rec(step="done")
