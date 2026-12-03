import pytest

from expense.policy_agent import build_agent
from tests.test_specialists import ask


@pytest.fixture(autouse=True)
def local_backend(monkeypatch):
    monkeypatch.setenv("RETRIEVER_BACKEND", "local")


async def test_uc1_answers_with_document_id_version_and_title():
    answer = await ask(build_agent(), "宿泊費の上限を教えて")
    assert '"doc_id": "lodging"' in answer
    assert '"version": 1' in answer
    assert "宿泊費の上限" in answer
    assert await ask(build_agent(), "宿泊費の上限を教えて") == answer


async def test_no_match_says_so_and_cites_nothing():
    answer = await ask(build_agent(), "今日の天気は？")
    assert "見つかりません" in answer
    assert '"doc_id"' not in answer


async def test_restricted_document_is_hidden_from_other_departments():
    # user-a は営業、user-exec は役員
    other = await ask(build_agent(), "役員の出張規程のグリーン車", user_id="user-a")
    owner = await ask(build_agent(), "役員の出張規程のグリーン車", user_id="user-exec")
    assert "exec_travel" not in other
    assert "30,000" not in other
    assert '"doc_id": "exec_travel"' in owner


async def test_unknown_user_is_treated_as_no_department():
    # A2A で user_id が届かないとき（A2A_USER_...）は、制限のない文書だけを読める（15.5）
    answer = await ask(build_agent(), "役員の出張規程のグリーン車", user_id="A2A_USER_abc")
    assert "exec_travel" not in answer


async def test_legacy_backend_is_unchanged(monkeypatch):
    monkeypatch.delenv("RETRIEVER_BACKEND")
    assert "POL-002" in await ask(build_agent(), "宿泊費の上限を教えて")
