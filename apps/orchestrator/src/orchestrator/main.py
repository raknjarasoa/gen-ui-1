"""AG-UI endpoint, written by hand so every protocol event is visible (and logged).

POST /agui (port 8100)  body: RunAgentInput  ->  text/event-stream of AG-UI events:
  RUN_STARTED, TOOL_CALL_START/ARGS/END/RESULT, CUSTOM "a2ui" (A2UI messages), TEXT_MESSAGE_*, RUN_FINISHED
A2UI travels in CUSTOM events, outside the LLM context. A UI action (chart click) is handled
deterministically, without the LLM.
"""

import json
import time
import uuid
from collections.abc import AsyncIterator

import uvicorn
from ag_ui.core import (
    CustomEvent,
    RunAgentInput,
    RunErrorEvent,
    RunFinishedEvent,
    RunStartedEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
    TextMessageStartEvent,
    ToolCallArgsEvent,
    ToolCallEndEvent,
    ToolCallResultEvent,
    ToolCallStartEvent,
)
from ag_ui.encoder import EventEncoder
from contracts.view_spec import apply_patch
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from py_common import bind_trace, get_logger, settings, setup_logging

from orchestrator import surfaces
from orchestrator.agent import ui_agent

log = get_logger()
app = FastAPI(title="orchestrator (AG-UI)")
runner = Runner(app_name="pnl", agent=ui_agent, session_service=InMemorySessionService(), auto_create_session=True)
encoder = EventEncoder()


def user_text(run: RunAgentInput, selected: int = 0, view: str = "") -> str:
    """Last user message, plus the AG-UI context meant for the LLM. The selection itself stays in thread state:
    the model only learns how many rows are selected. `view` is the title of the view on screen, which a drill
    (done without the LLM) may have changed since the model last saw it."""
    message = next((m for m in reversed(run.messages) if m.role == "user"), None)
    content = getattr(message, "content", "") or ""
    text = content if isinstance(content, str) else " ".join(getattr(p, "text", "") for p in content)
    extra = [f"{c.description} : {c.value}" for c in run.context or []]
    if view:
        extra.append(f"vue affichée : {view}")
    if selected:
        extra.append(f"{selected} ligne(s) sélectionnée(s) dans la grille (explain_selection)")
    return text + (f"\n\nContexte : {' | '.join(extra)}" if extra else "")


def read_selection(run: RunAgentInput) -> list[dict]:
    """AG-UI state from the browser: the selected grid rows, reduced to their keys."""
    rows = run.state.get("selection") if isinstance(run.state, dict) else None
    if not isinstance(rows, list):
        return []
    return [
        {"book": str(r["book"]), "trader": str(r["trader"])}
        for r in rows
        if isinstance(r, dict) and r.get("book") and r.get("trader")
    ]


def a2ui_events(thread_id: str) -> list[CustomEvent]:
    messages = surfaces.drain(thread_id)
    if messages:
        log.info("a2ui.emit", messages=len(messages))
    return [CustomEvent(name="a2ui", value={"messages": messages})] if messages else []


async def handle_action(run: RunAgentInput, action: dict) -> AsyncIterator:
    """Drill-down on a click: a deterministic patch of the ViewSpec, no LLM involved."""
    name, context = action.get("name"), action.get("context") or {}
    log.info("a2ui.action", name=name, context=context)
    thread = surfaces.THREADS[run.thread_id]
    if name != "drill" or thread.view is None:
        raise ValueError(f"action inconnue ou aucune vue : {name}")
    dim, value = context["dimension"], context["value"]
    ops = [{"op": "add", "path": f"/filters/{dim}", "value": [value]}]
    if dim in surfaces.DRILL and thread.view.groupBy == [dim]:
        ops.append({"op": "replace", "path": "/groupBy", "value": [surfaces.DRILL[dim]]})
    await surfaces.show(run.thread_id, apply_patch(thread.view, ops))
    for event in a2ui_events(run.thread_id):
        yield event


async def handle_message(run: RunAgentInput) -> AsyncIterator:
    thread = surfaces.THREADS[run.thread_id]
    thread.selection = read_selection(run)
    view = thread.view.title() if thread.view else ""
    message = types.Content(role="user", parts=[types.Part(text=user_text(run, len(thread.selection), view))])
    async for event in runner.run_async(user_id="demo", session_id=run.thread_id, new_message=message):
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
        for e in a2ui_events(run.thread_id):
            yield e
        text = "".join(p.text or "" for p in (event.content.parts if event.content else None) or [] if not p.thought)
        if text and not event.partial and event.author == ui_agent.name:
            message_id = str(uuid.uuid4())
            yield TextMessageStartEvent(message_id=message_id, role="assistant")
            yield TextMessageContentEvent(message_id=message_id, delta=text)
            yield TextMessageEndEvent(message_id=message_id)


@app.post("/agui")
async def agui(run: RunAgentInput) -> StreamingResponse:
    async def stream():
        surfaces.current_trace.set(run.run_id)
        bind_trace(run.run_id)
        start = time.perf_counter()
        action = (run.forwarded_props or {}).get("a2uiAction")
        log.info("agui.run.start", thread=run.thread_id, kind="action" if action else "message")
        yield encoder.encode(RunStartedEvent(thread_id=run.thread_id, run_id=run.run_id))
        try:
            async with surfaces.THREADS[run.thread_id].lock:
                events = handle_action(run, action) if action else handle_message(run)
                async for event in events:
                    yield encoder.encode(event)
            yield encoder.encode(RunFinishedEvent(thread_id=run.thread_id, run_id=run.run_id))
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
