"""Re-measurement 3: which Gemini models answer at which location (one call each). Results: ../results/recheck/models.json"""
import json, os, re, datetime
from google import genai
import google.auth
P = os.environ.get("GOOGLE_CLOUD_PROJECT") or google.auth.default()[1]; out = []
for model in ("gemini-2.5-flash", "gemini-3.5-flash-lite"):
    for loc in ("us-central1", "global"):
        r = {"model": model, "location": loc, "t_jst": datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime("%H:%M:%S")}
        try:
            c = genai.Client(vertexai=True, project=P, location=loc)
            r["ok"] = True; r["text"] = (c.models.generate_content(model=model, contents="1+1は？数字だけ答えて。").text or "")[:20]
        except Exception as e:
            r["ok"] = False; r["error"] = f"{type(e).__name__}: {str(e)[:160]}"; r["error"] = re.sub(r"projects/[^/]+", "projects/<project>", r["error"])
        out.append(r); print(json.dumps(r, ensure_ascii=False), flush=True)
json.dump(out, open("../results/recheck/models.json", "w"), ensure_ascii=False, indent=1)
