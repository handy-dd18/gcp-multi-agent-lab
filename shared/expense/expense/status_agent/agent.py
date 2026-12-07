from __future__ import annotations

from typing import Any

from google.adk.agents import Agent
from google.adk.tools import ToolContext

from expense.common.config import build_model
from expense.common.stub_model import CallTool, Rule, StubLlm
from expense.data import get_application, list_applications

NAME = "status_agent"
DESCRIPTION = "経費の申請の状況（承認待ち、差戻し、承認済み、支払済み）を答える。"
INSTRUCTION = (
    "あなたは経費の申請状況の担当です。申請番号（APP-で始まる）が分かれば get_application_tool、"
    "分からなければ list_my_applications_tool で調べ、"
    "結果だけを根拠に日本語で簡潔に答えてください。他の人の申請は答えないでください。"
)


# Set per invocation by a caller whose user_id is not the person (spec 003: the owner of a
# shared conversation). `temp:` state is never stored, and the model cannot write it.
ACTOR_KEY = "temp:actor_id"


def applicant_of(tool_context: ToolContext) -> str:
    return tool_context.state.get(ACTOR_KEY) or tool_context.user_id


def get_application_tool(application_id: str, tool_context: ToolContext) -> dict[str, Any]:
    """申請番号から申請を取得する。呼び出した本人の申請だけを返す。

    Args:
        application_id: 申請番号（例：APP-0001）。

    Returns:
        申請の内容。見つからない、または本人の申請でないときは error を返す。
    """
    application = get_application(application_id)
    if application is None or application["applicant"] != applicant_of(tool_context):
        return {"error": f"{application_id} は見つかりません。"}
    return {"application": application}


def list_my_applications_tool(tool_context: ToolContext) -> dict[str, Any]:
    """呼び出した本人の申請を一覧する。

    Returns:
        本人の申請の一覧。
    """
    return {"applications": list_applications(applicant_of(tool_context))}


def stub_model() -> StubLlm:
    return StubLlm(
        owner=NAME,
        rules=[
            Rule(
                keywords=("APP-",),
                action=CallTool(
                    "get_application_tool", from_text={"application_id": r"(APP-\d{4})"}
                ),
            ),
            Rule(keywords=("",), action=CallTool("list_my_applications_tool")),
        ],
    )


def build_agent(name: str = NAME) -> Agent:
    return Agent(
        name=name,
        model=build_model(stub_model()),
        description=DESCRIPTION,
        instruction=INSTRUCTION,
        tools=[get_application_tool, list_my_applications_tool],
    )
