from __future__ import annotations

import pytest
from google.adk.runners import InMemoryRunner
from google.genai import types

from expense.policy_agent import build_agent as build_policy_agent
from expense.status_agent import build_agent as build_status_agent


async def ask(agent, text: str, user_id: str = "user-a") -> str:
    runner = InMemoryRunner(agent=agent, app_name="test")
    session = await runner.session_service.create_session(app_name="test", user_id=user_id)
    message = types.Content(role="user", parts=[types.Part(text=text)])
    texts = []
    async for event in runner.run_async(
        user_id=user_id, session_id=session.id, new_message=message
    ):
        if event.content and event.content.parts:
            texts.extend(p.text for p in event.content.parts if p.text)
    return "".join(texts)


async def test_uc1_policy_agent_answers_from_policy():
    answer = await ask(build_policy_agent(), "宿泊費の上限を教えて")
    assert "POL-002" in answer
    assert await ask(build_policy_agent(), "宿泊費の上限を教えて") == answer


async def test_uc2_status_by_application_id():
    answer = await ask(build_status_agent(), "APP-0002 の状況は？")
    assert "差戻し" in answer


async def test_uc2_lists_only_own_applications():
    answer = await ask(build_status_agent(), "私の申請の状況を教えて", user_id="user-a")
    assert "APP-0001" in answer
    assert "user-b" not in answer


@pytest.mark.parametrize("user_id", ["user-b"])
async def test_uc2_hides_other_users_application(user_id):
    answer = await ask(build_status_agent(), "APP-0001 の状況は？", user_id=user_id)
    assert "見つかりません" in answer
    assert "承認待ち" not in answer
