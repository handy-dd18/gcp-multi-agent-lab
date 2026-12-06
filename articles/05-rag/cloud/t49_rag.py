"""T-49: VertexAiRagRetrieval with a function tool, real Gemini (global). Results: ../results/t49_rag.json."""
import asyncio, json, os, datetime
os.environ.update({"GOOGLE_GENAI_USE_VERTEXAI": "true", "GOOGLE_CLOUD_LOCATION": "global"})
import vertexai
from vertexai import rag
from google.adk.agents import LlmAgent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.tools.retrieval.vertex_ai_rag_retrieval import VertexAiRagRetrieval
from google.genai import types
P = os.environ["GOOGLE_CLOUD_PROJECT"]; MODEL = os.environ.get("T49_MODEL", "gemini-3.5-flash-lite")
vertexai.init(project=P, location="us-central1")
CORPUS = [c for c in rag.list_corpora() if c.display_name == "policy-docs-a05"][0].name

def get_time() -> str:
    """Return the current time in Japan."""
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime("%H:%M")

def rag_tool():
    return VertexAiRagRetrieval(name="policy_retrieval", description="経費規程を検索する",
                                rag_resources=[rag.RagResource(rag_corpus=CORPUS)], similarity_top_k=3)

async def run(label, tools, q):
    agent = LlmAgent(name="a05r", model=MODEL, tools=tools, instruction="経費規程の質問には検索で調べて答える。現在時刻は get_time を使う。")
    ss = InMemorySessionService(); await ss.create_session(app_name="t49r", user_id="u", session_id="s")
    calls, final, err = [], "", None
    try:
        async for ev in Runner(agent=agent, app_name="t49r", session_service=ss).run_async(
                user_id="u", session_id="s", new_message=types.Content(role="user", parts=[types.Part(text=q)])):
            for p in (ev.content.parts if ev.content else []):
                if p.function_call: calls.append(p.function_call.name)
            if ev.grounding_metadata: calls.append("grounding_metadata")
            if ev.is_final_response() and ev.content: final = "".join(p.text or "" for p in ev.content.parts)
    except Exception as e:
        err = f"{type(e).__name__}: {str(e)[:300]}"
    return {"label": label, "model": MODEL, "calls": calls, "final": final[:200], "error": err}

async def main():
    out = []
    for label, tools, q in [("rag_only", [rag_tool()], "宿泊費の上限を規程で調べて教えて。"),
                            ("rag+function", [get_time, rag_tool()], "宿泊費の上限を規程で調べて、そのあと現在時刻も教えて。")]:
        r = await run(label, tools, q); out.append(r); print(json.dumps(r, ensure_ascii=False)[:500], flush=True)
    json.dump(out, open("../results/t49_rag.json", "w"), ensure_ascii=False, indent=1)
asyncio.run(main())
