import json

from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types
from py_replay import RecordingLlm, ReplayLlm, _render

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


def tool_result(name, response):
    return types.Content(
        role="user", parts=[types.Part(function_response=types.FunctionResponse(name=name, response=response))]
    )


async def test_a_tool_error_is_reported_not_the_success_text(tmp_path):
    path = tmp_path / "c.json"
    path.write_text(json.dumps(CASSETTE))
    user = types.Content(role="user", parts=[types.Part(text="Pourquoi EQD-3 ?")])
    call = types.Content(role="model", parts=[types.Part(function_call=types.FunctionCall(name="explain"))])
    text = await answer(
        ReplayLlm(cassette=path), request(user, call, tool_result("explain", {"erreur": "book inconnu"}))
    )
    assert text.text == "Je n'ai pas pu le faire : book inconnu."


class TwoCalls(BaseLlm):
    """A local model stub: two parallel tool calls, then a reply once both results are back."""

    model: str = "stub"

    async def generate_content_async(self, llm_request, stream=False):
        if any(p.function_response for c in llm_request.contents for p in c.parts or []):
            parts = [types.Part(text="Fait.")]
        else:
            parts = [
                types.Part(function_call=types.FunctionCall(name="a", args={"x": 1})),
                types.Part(function_call=types.FunctionCall(name="b", args={})),
            ]
        yield LlmResponse(content=types.Content(role="model", parts=parts))


async def test_recording_keeps_parallel_calls_and_the_whole_prompt(tmp_path):
    path = tmp_path / "rec.json"
    recorder = RecordingLlm(inner=TwoCalls(), cassette=path)
    prompt = "x" * 100 + " book A"
    user = types.Content(role="user", parts=[types.Part(text=prompt)])
    calls = [p async for r in recorder.generate_content_async(request(user)) for p in r.content.parts]
    both = types.Content(
        role="user",
        parts=[types.Part(function_response=types.FunctionResponse(name=n, response={})) for n in ("a", "b")],
    )
    [_ async for _ in recorder.generate_content_async(request(user, types.Content(role="model", parts=calls), both))]

    replay = ReplayLlm(cassette=path)
    first = [r async for r in replay.generate_content_async(request(user))][0].content.parts
    assert [p.function_call.name for p in first] == ["a", "b"]
    assert (await answer(replay, request(user, types.Content(role="model", parts=calls), both))).text == "Fait."
    other = types.Content(role="user", parts=[types.Part(text="x" * 100 + " book B")])
    assert "mode replay" in (await answer(replay, request(other))).text  # same prefix, different question


async def test_recording_calls_the_inner_model_by_its_own_name(tmp_path):
    """ADK puts the agent's model name ("recording") in the request; LiteLlm would send that name to the server."""
    seen = []

    class Inner(TwoCalls):
        async def generate_content_async(self, llm_request, stream=False):
            seen.append(llm_request.model)
            async for r in super().generate_content_async(llm_request, stream):
                yield r

    recorder = RecordingLlm(inner=Inner(model="openai/deepseek-flash"), cassette=tmp_path / "rec.json")
    user = types.Content(role="user", parts=[types.Part(text="book A")])
    [_ async for _ in recorder.generate_content_async(LlmRequest(model="recording", contents=[user]))]
    assert seen == ["openai/deepseek-flash"]


async def test_replay_never_repeats_a_tool_call_past_the_recorded_steps(tmp_path):
    """A recording can end on a call (the model said nothing after it): replaying it again would loop forever."""
    path = tmp_path / "rec.json"
    path.write_text(json.dumps([{"when": "enregistre", "steps": [{"call": {"name": "save_layout", "args": {}}}]}]))
    user = types.Content(role="user", parts=[types.Part(text="enregistre")])
    call = types.Content(
        role="model", parts=[types.Part(function_call=types.FunctionCall(name="save_layout", args={}))]
    )
    done = types.Content(
        role="user", parts=[types.Part(function_response=types.FunctionResponse(name="save_layout", response={}))]
    )
    after = [r async for r in ReplayLlm(cassette=path).generate_content_async(request(user, call, done))][0]
    assert not any(p.function_call for p in after.content.parts)
