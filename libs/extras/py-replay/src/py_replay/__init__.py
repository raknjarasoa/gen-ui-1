"""Replay mode: an ADK model that answers from a cassette instead of calling an LLM server.

Only the model is replaced: tools, A2A, MCP, DuckDB and the browser all run for real.

Cassette format (JSON list of turns, first match wins):
    {"when": "regex on the user text (named groups usable as {name})",
     "steps": [{"call": {"name": "show_pnl", "args": {...}}}, {"text": "Total : {totals.pnl_daily:,.0f} EUR"}]}

Step i is played after i tool-result messages have come back for the current user message; past the last step,
replay only repeats its text, never a tool call.
A step is one model response: {"call": ...}, {"calls": [...]} (parallel calls) and/or {"text": ...}.
In a text step, {a.b} reads the last tool result (dotted path) and {name} a regex group.
If the last tool result is an error ({"erreur": ...}), replay says so instead of playing the success text.
"""

import json
import os
import re
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types
from py_common.mcp import unwrap_mcp


def _last_user_text(request: LlmRequest) -> tuple[str, int]:
    """Text of the last user message, and how many tool results followed it."""
    results = 0
    for content in reversed(request.contents):
        parts = content.parts or []
        if any(p.function_response for p in parts):
            results += 1
            continue
        text = "".join(p.text or "" for p in parts)
        if content.role == "user" and text:
            return text, results
    return "", results


def _last_tool_result(request: LlmRequest) -> dict:
    for content in reversed(request.contents):
        for p in content.parts or []:
            if p.function_response:
                return unwrap_mcp(dict(p.function_response.response or {}))
    return {}


def _render(template: str, groups: dict, result: dict) -> str:
    def resolve(match: re.Match) -> str:
        path, fmt = match.group(1), match.group(2) or ""
        value: Any = groups.get(path, result)
        if path not in groups:
            for key in path.split("."):
                if isinstance(value, list) and key.isdigit() and int(key) < len(value):
                    value = value[int(key)]
                else:
                    value = value.get(key) if isinstance(value, dict) else None
        if value is None:
            return "?"
        try:
            text = format(value, fmt)
            return text.replace(",", " ") if "," in fmt else text  # French thousands separator
        except (ValueError, TypeError):
            return str(value)

    return re.sub(r"\{([\w.]+)(?::([^}]*))?\}", resolve, template)


def _fill(args: Any, groups: dict) -> Any:
    if isinstance(args, str):
        return _render(args, groups, {})
    if isinstance(args, list):
        return [_fill(a, groups) for a in args]
    if isinstance(args, dict):
        return {k: _fill(v, groups) for k, v in args.items()}
    return args


class ReplayLlm(BaseLlm):
    model: str = "replay"
    cassette: Path

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse]:
        _log_request(llm_request)
        text, results = _last_user_text(llm_request)
        turns = json.loads(self.cassette.read_text(encoding="utf-8"))
        for turn in turns:
            match = re.search(turn["when"], text, re.IGNORECASE | re.DOTALL)
            if not match:
                continue
            steps = turn["steps"]
            # Past the recorded steps, never call a tool again (that would loop): only the last text, if any.
            step = steps[results] if results < len(steps) else {"text": steps[-1].get("text", "")}
            groups = {k: v for k, v in match.groupdict().items() if v is not None}
            last = _last_tool_result(llm_request) if results else {}
            error = last.get("erreur") or last.get("error")
            if error:
                step = {"text": f"Je n'ai pas pu le faire : {error}."}
            calls = step.get("calls") or ([step["call"]] if "call" in step else [])
            parts = [
                types.Part(function_call=types.FunctionCall(name=c["name"], args=_fill(c["args"], groups)))
                for c in calls
            ]
            if "text" in step:
                parts.append(types.Part(text=_render(step["text"], groups, last)))
            yield LlmResponse(content=types.Content(role="model", parts=parts))
            return
        yield LlmResponse(
            content=types.Content(
                role="model",
                parts=[
                    types.Part(
                        text=f"(mode replay) Aucune réponse enregistrée pour : « {text[:120]} ». "
                        "Essayez une suggestion, ou lancez avec LLM_MODE=live."
                    )
                ],
            )
        )


def _log_request(llm_request: LlmRequest) -> None:
    """Test hook: REPLAY_REQUEST_LOG=path appends every model request, to prove what an LLM would see."""
    path = os.environ.get("REPLAY_REQUEST_LOG")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(llm_request.model_dump_json(exclude_none=True) + "\n")


class RecordingLlm(BaseLlm):
    """Live model that also appends each (user text -> steps) exchange to the cassette, for later replay."""

    model: str = "recording"
    inner: BaseLlm
    cassette: Path

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse]:
        text, results = _last_user_text(llm_request)
        calls, texts = [], []
        # ADK names the agent's model in the request ("recording"); LiteLlm would send that name to the server.
        llm_request.model = self.inner.model
        async for response in self.inner.generate_content_async(llm_request, stream):
            for p in (response.content.parts if response.content else None) or []:
                if p.function_call:
                    calls.append({"name": p.function_call.name, "args": p.function_call.args or {}})
                elif p.text and not response.partial and not p.thought:
                    texts.append(p.text)
            yield response
        step: dict = {"call": calls[0]} if len(calls) == 1 else ({"calls": calls} if calls else {})
        if texts:
            step["text"] = "".join(texts)
        turns = json.loads(self.cassette.read_text(encoding="utf-8")) if self.cassette.exists() else []
        when = "^" + re.escape(text) + "$"  # the whole prompt: a shared prefix must not replay another answer
        turn = next((t for t in turns if t["when"] == when), None)
        if turn is None:
            turn = {"when": when, "steps": []}
            turns.insert(0, turn)
        turn["steps"] = [*turn["steps"][:results], step]
        self.cassette.write_text(json.dumps(turns, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
