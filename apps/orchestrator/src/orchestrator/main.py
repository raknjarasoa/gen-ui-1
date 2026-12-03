"""AG-UI endpoint, written by hand so every protocol event is visible (and logged).

POST /agui (port 8100)  body: RunAgentInput, whose `state` is the browser's AgentState  ->  text/event-stream:
  RUN_STARTED, TOOL_CALL_START/ARGS/END/RESULT, STATE_DELTA (one per widget changed), TEXT_MESSAGE_*, RUN_FINISHED
The tools patch the run's copy of the state (agent_state.py); the browser applies the deltas to its LayoutStore.
"""

import asyncio
import json
import time
import uuid
from collections import defaultdict
from collections.abc import AsyncIterator

import uvicorn
from ag_ui.core import (
    RunAgentInput,
    RunErrorEvent,
    RunFinishedEvent,
    RunStartedEvent,
    StateDeltaEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
    TextMessageStartEvent,
    ToolCallArgsEvent,
    ToolCallEndEvent,
    ToolCallResultEvent,
    ToolCallStartEvent,
)
from ag_ui.encoder import EventEncoder
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from py_common import bind_trace, get_logger, settings, setup_logging

from orchestrator import agent_state
from orchestrator.agent import ui_agent

log = get_logger()
app = FastAPI(title="orchestrator (AG-UI)")
runner = Runner(app_name="pnl", agent=ui_agent, session_service=InMemorySessionService(), auto_create_session=True)
encoder = EventEncoder()
# One run at a time per conversation: a newer run waits, so its state copy starts from the latest deltas.
LOCKS: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


def user_text(run_input: RunAgentInput, state: dict) -> str:
    """Last user message, plus what the LLM needs of the state. Never the selection itself (book and trader names
    are read by code only), never the widgets: the LLM opens them with find_widgets."""
    message = next((m for m in reversed(run_input.messages) if m.role == "user"), None)
    content = getattr(message, "content", "") or ""
    text = content if isinstance(content, str) else " ".join(getattr(p, "text", "") for p in content)
    page = state["page"]
    context = [f"page {page['kind']} {page['id']}, {len(state['widgets'])} widget(s)"]
    if state["selection"]:
        context.append(f"{len(state['selection'])} ligne(s) sélectionnée(s) (explain_selection)")
    if state["conflicts"]:
        context.append(f"modifiés à la main pendant ta dernière action, non touchés : {', '.join(state['conflicts'])}")
    return f"{text}\n\nContexte : {' | '.join(context)}"


def state_deltas(run: agent_state.Run) -> list[StateDeltaEvent]:
    deltas = agent_state.drain(run)
    for delta in deltas:
        log.info("agui.state_delta", ops=[f"{op['op']} {op['path']}" for op in delta])
    return [StateDeltaEvent(delta=delta) for delta in deltas]


async def handle_message(run_input: RunAgentInput) -> AsyncIterator:
    run = agent_state.start(run_input.thread_id, run_input.state, run_input.run_id)
    message = types.Content(role="user", parts=[types.Part(text=user_text(run_input, run.state))])
    async for event in runner.run_async(user_id="demo", session_id=run_input.thread_id, new_message=message):
        for call in event.get_function_calls():
            log.info("agui.tool_call", tool=call.name)
            yield ToolCallStartEvent(tool_call_id=call.id, tool_call_name=call.name)
            yield ToolCallArgsEvent(tool_call_id=call.id, delta=json.dumps(call.args or {}, ensure_ascii=False))
            yield ToolCallEndEvent(tool_call_id=call.id)
        for result in event.get_function_responses():
            yield ToolCallResultEvent(
                message_id=str(uuid.uuid4()),
                tool_call_id=result.id,
                content=json.dumps(result.response, ensure_ascii=False, default=str),
            )
        for delta in state_deltas(run):  # right after the tool: the user sees each change as it is made
            yield delta
        text = "".join(p.text or "" for p in (event.content.parts if event.content else None) or [] if not p.thought)
        if text and not event.partial and event.author == ui_agent.name:
            message_id = str(uuid.uuid4())
            yield TextMessageStartEvent(message_id=message_id, role="assistant")
            yield TextMessageContentEvent(message_id=message_id, delta=text)
            yield TextMessageEndEvent(message_id=message_id)


@app.post("/agui")
async def agui(run_input: RunAgentInput) -> StreamingResponse:
    async def stream():
        bind_trace(run_input.run_id)
        start = time.perf_counter()
        log.info("agui.run.start", thread=run_input.thread_id)
        yield encoder.encode(RunStartedEvent(thread_id=run_input.thread_id, run_id=run_input.run_id))
        try:
            async with LOCKS[run_input.thread_id]:
                async for event in handle_message(run_input):
                    yield encoder.encode(event)
            yield encoder.encode(RunFinishedEvent(thread_id=run_input.thread_id, run_id=run_input.run_id))
            log.info("agui.run.end", ms=round((time.perf_counter() - start) * 1000))
        except Exception as exc:  # the browser shows the error; the log keeps the stack trace
            log.exception("agui.run.error", error=str(exc))
            yield encoder.encode(RunErrorEvent(message=str(exc)))

    return StreamingResponse(stream(), media_type=encoder.get_content_type())


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "llm_mode": settings.llm_mode, "dataset": settings.dataset}


def main() -> None:
    setup_logging("orchestrator")
    log.info("agui.start", url=f"http://127.0.0.1:{settings.orchestrator_port}/agui", llm_mode=settings.llm_mode)
    uvicorn.run(app, host="127.0.0.1", port=settings.orchestrator_port, log_level="warning")


if __name__ == "__main__":
    main()
