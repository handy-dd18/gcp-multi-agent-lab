"""InMemoryMemoryService: which parts of a Japanese sentence a query can match (local only)."""

import asyncio
from importlib.metadata import version
from google.adk.events.event import Event
from google.adk.memory import InMemoryMemoryService
from google.adk.sessions import InMemorySessionService
from google.genai import types
STORED="大阪出張のとき、宿泊先の領収書は会社名の宛名でもらうようにしている"
async def main():
    ss=InMemorySessionService(); m=InMemoryMemoryService()
    s=await ss.create_session(app_name="a",user_id="u")
    await ss.append_event(s,Event(author="user",content=types.Content(role="user",parts=[types.Part(text=STORED)])))
    await m.add_session_to_memory(await ss.get_session(app_name="a",user_id="u",session_id=s.id))
    print("google-adk",version("google-adk"))
    for q in ["領収書の宛名","領収書","宛名","会社名の宛名","レシートの名義はどうしていたか"]:
        r=await m.search_memory(app_name="a",user_id="u",query=q)
        print(q,"found" if r.memories else "not_found")
asyncio.run(main())
