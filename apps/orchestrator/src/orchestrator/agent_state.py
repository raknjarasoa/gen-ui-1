"""The run's copy of the AgentState: tools read it, patch it, and queue the changes as STATE_DELTA events.

main.py starts a Run from RunAgentInput.state and sends the outbox after each tool. One STATE_DELTA = one widget,
starting with `test rev`: if the user edited that widget meanwhile, the browser refuses only that one.
Agent patches never change rev, so two tools of the same run on the same widget both pass.
"""

import uuid
from dataclasses import dataclass, field

import jsonpatch
from contracts.agent_state import AgentState, WidgetState
from pydantic import ValidationError

# The agent may write the intent and the settings without a screen, never rev (nor anything else).
WRITABLE = ("/display", "/wizard", "/presentation")


@dataclass
class Run:
    state: dict  # the AgentState received, as JSON, patched as the tools go
    trace_id: str
    outbox: list[list[dict]] = field(default_factory=list)  # one JSON Patch per STATE_DELTA event


RUNS: dict[str, Run] = {}  # by thread id; main.py runs one at a time per thread


def run_of(tool_context) -> Run:
    """The run of the tool's conversation (an ADK ToolContext: its session id is the AG-UI thread id)."""
    return RUNS[tool_context.session.id]


def dump(model) -> dict:
    """Absent = default: the browser gets no nulls (same rule everywhere, see docs/learn.md)."""
    return model.model_dump(mode="json", exclude_none=True)


def start(thread_id: str, state: dict, trace_id: str) -> Run:
    # shortcut: an invalid incoming state fails the run (e.g. a Presentation naming a field the user removed
    # in the wizard); prune the Presentation in the wizard if that shows up in practice.
    RUNS[thread_id] = Run(state=dump(AgentState.model_validate(state)), trace_id=trace_id)
    return RUNS[thread_id]


def error(exc: ValidationError | jsonpatch.JsonPatchException | jsonpatch.JsonPointerException) -> str:
    """A short message for the LLM: it corrects its call from it."""
    if isinstance(exc, ValidationError):
        return "; ".join(f"{'/'.join(map(str, e['loc']))} : {e['msg']}" for e in exc.errors())
    return str(exc)


def patch_widget(run: Run, widget_id: str, ops: list[dict]) -> None:
    """Apply `ops` to one widget of the copy, validate the WHOLE widget, queue its STATE_DELTA.
    Raises ValueError with a message for the LLM; then nothing is queued."""
    before = run.state["widgets"].get(widget_id)
    if before is None:
        raise ValueError(f"widget inconnu : {widget_id}")
    if bad := [op["path"] for op in ops if not str(op.get("path", "")).startswith(WRITABLE)]:
        raise ValueError(f"chemins interdits {bad} : seulement {', '.join(WRITABLE)}")
    try:
        after = dump(WidgetState.model_validate(jsonpatch.apply_patch(before, ops)))
    except (ValidationError, jsonpatch.JsonPatchException, jsonpatch.JsonPointerException) as exc:
        raise ValueError(f"{widget_id} : {error(exc)}") from exc
    changes = jsonpatch.make_patch(before, after).patch  # the smallest delta, computed from validated JSON
    if changes:
        path = f"/widgets/{widget_id}"
        test = {"op": "test", "path": f"{path}/rev", "value": before["rev"]}
        run.outbox.append([test, *({**op, "path": path + op["path"]} for op in changes)])
        run.state["widgets"][widget_id] = after


def add_widget(run: Run, widget: dict) -> str:
    """A new widget: its id is random, so it can never overwrite one the user adds during the run."""
    try:
        value = dump(WidgetState.model_validate({"rev": 0, **widget}))
    except ValidationError as exc:
        raise ValueError(error(exc)) from exc
    widget_id = f"w-{uuid.uuid4().hex[:6]}"
    run.state["widgets"][widget_id] = value
    run.state["order"].append(widget_id)
    run.outbox.append(
        [
            {"op": "add", "path": f"/widgets/{widget_id}", "value": value},
            {"op": "add", "path": "/order/-", "value": widget_id},
        ]
    )
    return widget_id


def remove_widgets(run: Run, ids: list[str]) -> None:
    if unknown := [i for i in ids if i not in run.state["widgets"]]:
        raise ValueError(f"widgets inconnus : {unknown}")
    for widget_id in ids:
        rev = run.state["widgets"].pop(widget_id)["rev"]
        index = run.state["order"].index(widget_id)
        run.state["order"].pop(index)
        # Tested by value too: if the user reordered or removed widgets meanwhile, nothing is removed by mistake.
        run.outbox.append(
            [
                {"op": "test", "path": f"/widgets/{widget_id}/rev", "value": rev},
                {"op": "test", "path": f"/order/{index}", "value": widget_id},
                {"op": "remove", "path": f"/widgets/{widget_id}"},
                {"op": "remove", "path": f"/order/{index}"},
            ]
        )


def set_explain(run: Run, explain: dict) -> None:
    run.state["explain"] = explain
    run.outbox.append([{"op": "add", "path": "/explain", "value": explain}])


def drain(run: Run) -> list[list[dict]]:
    deltas, run.outbox = run.outbox, []
    return deltas
