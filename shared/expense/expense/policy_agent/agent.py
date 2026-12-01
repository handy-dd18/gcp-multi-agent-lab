from __future__ import annotations

from typing import Any

from google.adk.agents import Agent

from expense.common.config import build_model
from expense.common.stub_model import CallTool, Rule, StubLlm
from expense.data import search_policies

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


def stub_model() -> StubLlm:
    return StubLlm(
        owner=NAME,
        rules=[
            Rule(
                keywords=("",),
                action=CallTool("search_policies_tool", from_text={"query": r"(.+)"}),
            )
        ],
    )


def build_agent(name: str = NAME) -> Agent:
    return Agent(
        name=name,
        model=build_model(stub_model()),
        description=DESCRIPTION,
        instruction=INSTRUCTION,
        tools=[search_policies_tool],
    )
