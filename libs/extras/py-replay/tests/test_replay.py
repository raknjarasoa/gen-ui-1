import json

from google.adk.models.llm_request import LlmRequest
from google.genai import types
from py_replay import ReplayLlm, _render

CASSETTE = [
    {
        "when": "pourquoi (?P<book>[A-Z]+-\\d+)",
        "steps": [
            {"call": {"name": "explain", "args": {"book": "{book}"}}},
            {"text": "{book} : {total:,.0f} EUR, vega {factors.0.pnl:,.0f}"},
        ],
    },
]


def request(*contents):
    return LlmRequest(contents=list(contents))


async def answer(llm, req):
    return [r async for r in llm.generate_content_async(req)][0].content.parts[0]


async def test_plays_call_then_text_with_tool_result(tmp_path):
    path = tmp_path / "c.json"
    path.write_text(json.dumps(CASSETTE))
    llm = ReplayLlm(cassette=path)
    user = types.Content(role="user", parts=[types.Part(text="Pourquoi EQD-3 ?")])
    call = await answer(llm, request(user))
    assert call.function_call.name == "explain" and call.function_call.args == {"book": "EQD-3"}

    result = types.Content(
        role="user",
        parts=[
            types.Part(
                function_response=types.FunctionResponse(
                    name="explain", response={"total": -2000035.2, "factors": [{"pnl": -2030974}]}
                )
            )
        ],
    )
    text = await answer(llm, request(user, types.Content(role="model", parts=[call]), result))
    assert text.text == "EQD-3 : -2 000 035 EUR, vega -2 030 974"


async def test_unknown_question_says_so(tmp_path):
    path = tmp_path / "c.json"
    path.write_text("[]")
    part = await answer(ReplayLlm(cassette=path), request(types.Content(role="user", parts=[types.Part(text="?")])))
    assert "mode replay" in part.text


def test_missing_value_renders_as_question_mark():
    assert _render("{a.b} / {c:,.0f}", {}, {"c": 1234.5}) == "? / 1 234"
