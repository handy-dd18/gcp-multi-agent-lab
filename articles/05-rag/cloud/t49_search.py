"""T-49: VertexAiSearchTool with a function tool, real Gemini. Results go to ../results/t49_search.json."""
import asyncio, json, os, sys, time, datetime
os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "true")
os.environ.setdefault("GOOGLE_CLOUD_PROJECT", os.environ["GOOGLE_CLOUD_PROJECT"])
os.environ.setdefault("GOOGLE_CLOUD_LOCATION", "us-central1")
from google.adk.agents import LlmAgent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.tools import VertexAiSearchTool
from google.genai import types
MODEL = os.environ.get("T49_MODEL", "gemini-2.5-flash")
DS = f"projects/{os.environ['GOOGLE_CLOUD_PROJECT']}/locations/global/collections/default_collection/dataStores/policy-docs-a05"

def get_time() -> str:
    """Return the current time in Japan."""
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime("%H:%M")

async def run(label, tools, q):
    agent = LlmAgent(name="a05", model=MODEL, tools=tools,
                     instruction="経費規程の質問には検索ツールで調べて答える。現在時刻を聞かれたら get_time を使う。")
    ss = InMemorySessionService(); await ss.create_session(app_name="t49", user_id="u", session_id="s")
    rn = Runner(agent=agent, app_name="t49", session_service=ss)
    calls, final, err = [], "", None
    try:
        async for ev in rn.run_async(user_id="u", session_id="s", new_message=types.Content(role="user", parts=[types.Part(text=q)])):
            for p in (ev.content.parts if ev.content else []):
                if p.function_call: calls.append(p.function_call.name)
            if ev.is_final_response() and ev.content: final = "".join(p.text or "" for p in ev.content.parts)
            if ev.grounding_metadata: calls.append("grounding_metadata")
    except Exception as e:
        err = f"{type(e).__name__}: {str(e)[:300]}"
    return {"label": label, "model": MODEL, "calls": calls, "final": final[:200], "error": err}

async def main():
    q = "宿泊費の上限を規程で調べて、そのあと現在時刻も教えて。"
    out = []
    for label, tools in [("search_only", [VertexAiSearchTool(data_store_id=DS)]),
                         ("search_default+function", [get_time, VertexAiSearchTool(data_store_id=DS)]),
                         ("search_bypass+function", [get_time, VertexAiSearchTool(data_store_id=DS, bypass_multi_tools_limit=True)])]:
        r = await run(label, tools, q if "function" in label else "宿泊費の上限を規程で調べて教えて。")
        out.append(r); print(json.dumps(r, ensure_ascii=False)[:500], flush=True)
    json.dump(out, open("../results/t49_search.json", "w"), ensure_ascii=False, indent=1)
asyncio.run(main())
