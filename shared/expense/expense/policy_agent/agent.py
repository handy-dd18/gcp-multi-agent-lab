from __future__ import annotations

from typing import Any

from google.adk.agents import Agent
from google.adk.tools import ToolContext

from expense.common import faults
from expense.common.config import build_model
from expense.common.stub_model import CallTool, Rule, StubLlm
from expense.data import search_policies
from expense.rag.documents import department_of
from expense.rag.factory import get_retriever, retriever_backend

NAME = "policy_agent"
DESCRIPTION = "経費精算の規程（交通費、宿泊費、会食費、領収書、申請期限）について答える。"
INSTRUCTION = (
    "あなたは経費精算の規程の担当です。質問に関係する規程を search_policies で探し、"
    "見つかった規程の内容だけを根拠に、日本語で簡潔に答えてください。"
    "規程に書かれていないことは、書かれていないと答えてください。"
)


def search_policies_tool(query: str) -> dict[str, Any]:
    """規程を検索する。

    Args:
        query: 知りたい内容を表す文章またはキーワード。

    Returns:
        一致した規程（id、title、body）の一覧。
    """
    return {"policies": search_policies(query)}


INSTRUCTION_RAG = (
    "あなたは経費精算の規程の担当です。質問に関係する規程を search_policy_docs_tool で探し、"
    "現在の版の規程の内容だけを根拠に、日本語で簡潔に答えてください。"
    "答えには、根拠にした規程の題名と版を添えてください。"
    "該当する規程が見つからないときは、見つからないと答え、推測で答えないでください。"
)
SEARCH_LIMIT = 3


async def search_policy_docs_tool(query: str, tool_context: ToolContext) -> dict[str, Any]:
    """規程文書を検索する。呼び出した本人が閲覧できる文書だけが対象になる。

    Args:
        query: 知りたい内容を表す文章またはキーワード。

    Returns:
        status が ok のとき、hits に、根拠の候補（文書 ID、版、題名、本文、取り込み時刻）を、
        関連の強い順に入れる。該当がなければ status は no_match。
    """
    await faults.ainject(faults.POINT_RETRIEVER, target=NAME)
    hits = get_retriever().search(
        query, department=department_of(tool_context.user_id), limit=SEARCH_LIMIT
    )
    if not hits:
        return {"status": "no_match", "message": "該当する規程が見つかりません。", "hits": []}
    return {
        "status": "ok",
        "hits": [
            {
                "doc_id": h.doc_id,
                "version": h.version,
                "title": h.title,
                "text": h.text,
                "indexed_at": h.indexed_at,
            }
            for h in hits
        ],
    }


def stub_model() -> StubLlm:
    tool = "search_policies_tool" if retriever_backend() == "legacy" else "search_policy_docs_tool"
    return StubLlm(
        owner=NAME,
        rules=[Rule(keywords=("",), action=CallTool(tool, from_text={"query": r"(.+)"}))],
    )


def build_agent(name: str = NAME) -> Agent:
    rag = retriever_backend() != "legacy"
    return Agent(
        name=name,
        model=build_model(stub_model()),
        description=DESCRIPTION,
        instruction=INSTRUCTION_RAG if rag else INSTRUCTION,
        tools=[search_policy_docs_tool if rag else search_policies_tool],
    )
