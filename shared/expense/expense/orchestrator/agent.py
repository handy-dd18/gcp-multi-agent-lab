from __future__ import annotations

from collections.abc import Callable
from typing import Any

from google.adk.agents import Agent
from google.adk.agents.base_agent import BaseAgent
from google.adk.tools import AgentTool
from google.adk.tools.load_memory_tool import load_memory

from expense import policy_agent, status_agent
from expense.common.config import build_model
from expense.common.stub_model import CallTool, CallTools, Recall, Rule, Say, StubLlm

NAME = "orchestrator"
# The stub asks memory with a whole punctuation-delimited phrase: InMemoryMemoryService matches
# whole words only (T-13).
MEMORY_QUERY = "宿泊先の領収書は会社名の宛名でもらう"
DESCRIPTION = "経費精算の問い合わせを、規程の担当と申請状況の担当に振り分ける窓口。"
INSTRUCTION = (
    "あなたは経費精算の問い合わせ窓口です。自分では調べず、専門エージェントのツールを呼んで答えます。"
    "規程の質問は policy_agent、申請の状況の質問は status_agent を呼びます。"
    "両方に関わる質問は、両方を呼び、結果をまとめて日本語で簡潔に答えてください。"
)


def stub_model() -> StubLlm:
    to_policy = CallTool(policy_agent.NAME, from_text={"request": r"(.+)"})
    to_status = CallTool(status_agent.NAME, from_text={"request": r"(.+)"})
    return StubLlm(
        owner=NAME,
        rules=[
            Rule(
                ("担当部署は？",),
                Recall(
                    r"私の担当部署は(.+?)です",
                    "[stub] 担当部署は{0}です。",
                    "[stub] 担当部署は分かりません。",
                ),
            ),
            Rule(("私の担当部署は",), Say("[stub] 担当部署を記録しました。")),
            Rule(("以前",), CallTool("load_memory", args={"query": MEMORY_QUERY})),
            Rule(("規程", "申請"), CallTools((to_policy, to_status)), require_all=True),
            Rule(("申請", "APP-", "状況"), to_status),
            Rule(("",), to_policy),
        ],
    )


def build_specialists_in_process() -> list[BaseAgent]:
    """Sub-agent mode: the specialists run in this process (REQ-ARC-03)."""
    return [policy_agent.build_agent(), status_agent.build_agent()]


def build_agent(
    specialists: list[BaseAgent] | None = None,
    before_tool_callback: Callable[..., Any] | None = None,
) -> Agent:
    """Build the orchestrator. Each specialist is exposed to the model as a tool
    (see ADR-0008); `specialists` may hold in-process agents or remote A2A agents."""
    specialists = specialists if specialists is not None else build_specialists_in_process()
    return Agent(
        name=NAME,
        model=build_model(stub_model()),
        description=DESCRIPTION,
        instruction=INSTRUCTION,
        tools=[*(AgentTool(agent=agent) for agent in specialists), load_memory],
        before_tool_callback=before_tool_callback,
    )
