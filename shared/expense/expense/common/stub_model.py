"""A deterministic stand-in for the LLM (REQ-LOC-02).

`StubLlm` decides what to do from keywords in the last user message: call a tool, or answer with
fixed text. After a tool result comes back it answers with the result rendered as sorted JSON.
The same input always yields the same output, so fault injection and state checks can be repeated
without LLM cost. It checks the `model` fault point, so a rate limit can be injected.
"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncGenerator, Mapping
from dataclasses import dataclass, field
from typing import Any

from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import errors, types
from pydantic import Field

from . import faults


@dataclass(frozen=True)
class CallTool:
    """Call a tool. `from_text` maps an argument name to a regex whose first group, applied to
    the user text, supplies the value; `args` holds the fixed arguments and the fallbacks."""

    name: str
    args: Mapping[str, Any] = field(default_factory=dict)
    from_text: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class CallTools:
    """Call several tools in one model turn (parallel function calls)."""

    calls: tuple[CallTool, ...]


@dataclass(frozen=True)
class Say:
    text: str


@dataclass(frozen=True)
class Recall:
    """Answer from an earlier user message of the same conversation. `pattern`'s first group
    fills `{0}` in `template`; `otherwise` is said when no earlier message matches."""

    pattern: str
    template: str
    otherwise: str


@dataclass(frozen=True)
class Rule:
    """The first matching rule decides the action. A rule matches when any keyword is in the
    user text, or when all of them are, if `require_all` is set."""

    keywords: tuple[str, ...]
    action: CallTool | CallTools | Recall | Say
    require_all: bool = False

    def matches(self, text: str) -> bool:
        check = all if self.require_all else any
        return check(keyword in text for keyword in self.keywords)


DEFAULT_REPLY = "[stub] 対応できる内容が見つかりません。"


def _rate_limit_error(message: str) -> errors.ClientError:
    body = {"error": {"code": 429, "message": message, "status": "RESOURCE_EXHAUSTED"}}
    return errors.ClientError(429, body)


def _server_error(message: str) -> errors.ServerError:
    body = {"error": {"code": 503, "message": message, "status": "UNAVAILABLE"}}
    return errors.ServerError(503, body)


def _text_of(content: types.Content | None) -> str:
    if content is None or not content.parts:
        return ""
    return " ".join(part.text for part in content.parts if part.text)


def _function_responses(content: types.Content | None) -> list[types.FunctionResponse]:
    if content is None or not content.parts:
        return []
    return [part.function_response for part in content.parts if part.function_response]


def _render(responses: list[types.FunctionResponse]) -> str:
    rendered = [
        json.dumps(response.response, ensure_ascii=False, sort_keys=True, default=str)
        for response in responses
    ]
    return "[stub] " + " / ".join(rendered)


def _resolve_args(action: CallTool, text: str) -> dict[str, Any]:
    args = dict(action.args)
    for name, pattern in action.from_text.items():
        match = re.search(pattern, text)
        if match:
            args[name] = match.group(1)
    return args


def _response(*parts: types.Part) -> LlmResponse:
    return LlmResponse(content=types.Content(role="model", parts=list(parts)))


class StubLlm(BaseLlm):
    model: str = "stub"
    owner: str = ""  # the agent that uses this stub; a fault with a target matches it
    rules: list[Rule] = Field(default_factory=list)
    default: Say = Say(DEFAULT_REPLY)

    @classmethod
    def supported_models(cls) -> list[str]:
        return [r"stub.*"]

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse]:
        try:
            await faults.ainject(faults.POINT_MODEL, target=self.owner or None)
        except faults.InjectedRateLimit as exc:
            raise _rate_limit_error(str(exc)) from exc
        except faults.InjectedFault as exc:
            raise _server_error(str(exc)) from exc

        last = llm_request.contents[-1] if llm_request.contents else None
        responses = _function_responses(last)
        if responses:
            yield _response(types.Part(text=_render(responses)))
            return

        text = _text_of(last)
        action: CallTool | CallTools | Recall | Say = self.default
        for rule in self.rules:
            if rule.matches(text):
                action = rule.action
                break

        if isinstance(action, Recall):
            earlier = [_text_of(c) for c in llm_request.contents[:-1] if c.role == "user"]
            for old in reversed(earlier):
                match = re.search(action.pattern, old)
                if match:
                    yield _response(types.Part(text=action.template.format(match.group(1))))
                    return
            yield _response(types.Part(text=action.otherwise))
            return

        if isinstance(action, CallTool | CallTools):
            calls = action.calls if isinstance(action, CallTools) else (action,)
            yield _response(
                *(
                    types.Part(
                        function_call=types.FunctionCall(
                            name=call.name, args=_resolve_args(call, text)
                        )
                    )
                    for call in calls
                )
            )
        else:
            yield _response(types.Part(text=action.text))
