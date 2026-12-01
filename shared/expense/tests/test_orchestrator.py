from __future__ import annotations

from expense.orchestrator import build_agent

from .test_specialists import ask


async def test_uc1_policy_question():
    answer = await ask(build_agent(), "宿泊費の上限を教えて")
    assert "POL-002" in answer


async def test_uc2_status_question():
    answer = await ask(build_agent(), "APP-0002 の状況は？")
    assert "差戻し" in answer


async def test_uc2_other_users_application_is_not_shown():
    answer = await ask(build_agent(), "APP-0001 の状況は？", user_id="user-b")
    assert "承認待ち" not in answer


async def test_uc3_combines_both_specialists():
    answer = await ask(build_agent(), "交通費の規程と、私の申請の状況を教えて")
    assert "POL-001" in answer
    assert "APP-0001" in answer


async def test_same_input_gives_same_answer():
    text = "交通費の規程と、私の申請の状況を教えて"
    assert await ask(build_agent(), text) == await ask(build_agent(), text)
