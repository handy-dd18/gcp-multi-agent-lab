import sys, json, time; sys.path.insert(0, '.')
import vais
vais.call("DELETE", f"{vais.API}/{vais.DS}/branches/0/documents/travel")  # remove the colliding id from the first (invalid) run
r = vais.do_import(vais.upload(), "INCREMENTAL")
d = sorted(x["id"] for x in vais.docs())
out = {"step": "baseline", "seconds": r["seconds"], "error": r["error"], "metadata": r["metadata"], "docs": d,
       "search_taxi": vais.search("タクシーは事前の承認なしで使えますか", 5)}
json.dump(out, open("../results/vais/baseline.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps(out, ensure_ascii=False)[:600])
