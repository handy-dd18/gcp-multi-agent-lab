from __future__ import annotations

import pytest
from google.adk.models.llm_request import LlmRequest
from google.genai import errors, types

from expense.common import faults
from expense.common.faults import Fault
from expense.common.stub_model import DEFAULT_REPLY, CallTool, Rule, Say, StubLlm


def user_request(text: str) -> LlmRequest:
    content = types.Content(role="user", parts=[types.Part(text=text)])
    return LlmRequest(contents=[content])


def tool_result_request(name: str, response: dict) -> LlmRequest:
    part = types.Part(function_response=types.FunctionResponse(name=name, response=response))
    return LlmRequest(contents=[types.Content(role="user", parts=[part])])


async def run(llm: StubLlm, request: LlmRequest):
    return [response async for response in llm.generate_content_async(request)]


@pytest.fixture
def llm() -> StubLlm:
    return StubLlm(
        rules=[
            Rule(
                ("APP-",),
                CallTool(
                    "get_application_status",
                    {"application_id": "APP-0000"},
                    {"application_id": r"(APP-\d{4})"},
                ),
            ),
            Rule(("規程", "上限"), CallTool("search_policies", {"query": "宿泊"})),
            Rule(("こんにちは",), Say("[stub] こんにちは。")),
        ]
    )


async def test_keyword_makes_a_tool_call(llm):
    [response] = await run(llm, user_request("宿泊費の上限は？"))
    call = response.content.parts[0].function_call
    assert call.name == "search_policies"
    assert call.args == {"query": "宿泊"}
    assert response.content.role == "model"


async def test_tool_argument_is_taken_from_the_text(llm):
    [response] = await run(llm, user_request("APP-0002 の状況を教えて"))
    call = response.content.parts[0].function_call
    assert call.name == "get_application_status"
    assert call.args == {"application_id": "APP-0002"}


async def test_fallback_argument_is_used_when_the_pattern_does_not_match(llm):
    [response] = await run(llm, user_request("APP- の状況を教えて"))
    assert response.content.parts[0].function_call.args == {"application_id": "APP-0000"}


async def test_fixed_text_rule_answers_with_text(llm):
    [response] = await run(llm, user_request("こんにちは"))
    assert response.content.parts[0].text == "[stub] こんにちは。"


async def test_default_reply_when_no_rule_matches(llm):
    [response] = await run(llm, user_request("天気は？"))
    assert response.content.parts[0].text == DEFAULT_REPLY


async def test_first_matching_rule_wins(llm):
    [response] = await run(llm, user_request("APP-0001 の規程"))
    assert response.content.parts[0].function_call.name == "get_application_status"


async def test_tool_result_is_rendered_as_sorted_json(llm):
    [response] = await run(llm, tool_result_request("t", {"b": 2, "a": "あ"}))
    assert response.content.parts[0].text == '[stub] {"a": "あ", "b": 2}'


async def test_same_input_gives_the_same_output(llm):
    first = await run(llm, user_request("宿泊費の上限は？"))
    second = await run(llm, user_request("宿泊費の上限は？"))
    assert [r.model_dump() for r in first] == [r.model_dump() for r in second]


async def test_rate_limit_fault_raises_http_429(llm, fault_file):
    faults.activate(fault_file, [Fault(faults.POINT_MODEL, "rate_limit")])
    with pytest.raises(errors.ClientError) as info:
        await run(llm, user_request("こんにちは"))
    assert info.value.code == 429


async def test_error_fault_raises_http_503(llm, fault_file):
    faults.activate(fault_file, [Fault(faults.POINT_MODEL, "error")])
    with pytest.raises(errors.ServerError) as info:
        await run(llm, user_request("こんにちは"))
    assert info.value.code == 503


async def test_model_recovers_after_the_fault_is_cleared(llm, fault_file):
    faults.activate(fault_file, [Fault(faults.POINT_MODEL, "rate_limit")])
    with pytest.raises(errors.ClientError):
        await run(llm, user_request("こんにちは"))

    faults.clear(fault_file)
    [response] = await run(llm, user_request("こんにちは"))
    assert response.content.parts[0].text == "[stub] こんにちは。"


def test_stub_model_names_are_supported():
    assert StubLlm.supported_models() == ["stub.*"]
