"""Per-conversation UI state, owned by the orchestrator (not by the LLM).

shortcut: in-memory, lost on restart and single-process only; move to Redis/DB to restore a view after reload.
"""

import asyncio
from collections import defaultdict
from contextvars import ContextVar
from dataclasses import dataclass, field

import httpx
from contracts.view_spec import ViewSpec
from py_common import get_logger, settings

from orchestrator import render

log = get_logger()
current_trace: ContextVar[str] = ContextVar("current_trace", default="")

# Next level when the user drills into a chart bar or a grid group.
DRILL = {"business_line": "desk", "desk": "book", "book": "trader", "trader": "instrument"}


@dataclass
class Thread:
    view: ViewSpec | None = None
    as_of: str | None = None  # séance actually displayed (the view may say "latest")
    selection: list[dict] = field(default_factory=list)  # grid rows {book, trader}: code only, never the LLM
    created: set[str] = field(default_factory=set)
    outbox: list[dict] = field(default_factory=list)  # A2UI messages waiting for the AG-UI stream
    # One run at a time per conversation: a newer run waits, so it is always the last to commit its view.
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


THREADS: dict[str, Thread] = defaultdict(Thread)


async def show(thread_id: str, view: ViewSpec) -> dict:
    """Fetch the data for `view` through A2A, queue the A2UI messages, return a short summary for the LLM."""
    thread = THREADS[thread_id]
    # shortcut: bridge until step 4 of plan v5, which deletes this file: the old chat reads rows from app-api.
    body = {"measures": view.measures, "groupBy": view.groupBy, "filters": view.filters}
    async with httpx.AsyncClient(base_url=settings.app_api_url, headers={"x-trace-id": current_trace.get()}) as http:
        response = await http.post("/api/compute", json={**body, "asOf": view.asOf.isoformat() if view.asOf else None})
    if response.status_code == 400:  # refused by the backend: tell the LLM, keep the current view
        return {"erreur": response.json()["detail"]}
    response.raise_for_status()
    data = response.json()
    view = render.drawable(view, data["rows"])
    views_changed = thread.view is None or thread.view.views != view.views
    messages = render.main_surface(view, data, created=render.MAIN in thread.created, views_changed=views_changed)
    thread.outbox += messages
    thread.created.add(render.MAIN)
    thread.view = view
    thread.as_of = data["as_of"]
    log.info("a2ui.queue", surface=render.MAIN, messages=[next(k for k in m if k != "version") for m in messages])
    # Only aggregates go back to the LLM: rows stay in the UI data model (see the sentinel test).
    return {
        "status": "affiché",
        "as_of": data["as_of"],
        "date": render.fr_date(data["as_of"]),
        "totaux": data["totals"],
        "lignes_sans_cours": len(data["missing"]),
        "vue": view.model_dump(mode="json", exclude_none=True),
    }


def show_explain(thread_id: str, explain: dict) -> None:
    thread = THREADS[thread_id]
    thread.outbox += render.explain_surface(explain, created=render.EXPLAIN in thread.created)
    thread.created.add(render.EXPLAIN)
    log.info("a2ui.queue", surface=render.EXPLAIN)


def drain(thread_id: str) -> list[dict]:
    thread = THREADS[thread_id]
    messages, thread.outbox = thread.outbox, []
    return messages
