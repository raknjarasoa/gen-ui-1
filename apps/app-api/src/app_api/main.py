"""app-api: the stand-in for your app's backend (port 8103). It owns the PnL computation and the saved layouts.

The browser calls it for rows and layouts (REST, /api/*, through the Angular proxy). The agents never call it
directly: mcp-pnl is their door, and only reaches the aggregated routes (/semantic-layer, /totals, /explain).
"""

import time
from typing import Literal

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from py_common import bind_trace, get_logger, settings, setup_logging
from py_common.config import REPO_ROOT
from pydantic import BaseModel, Field

from app_api import layouts
from app_api.pnl import PnlStore

log = get_logger()
store = PnlStore(REPO_ROOT / "data" / settings.dataset)
layouts.load()
app = FastAPI(title="app-api")


class GridConfig(BaseModel):
    """A widget's gridConfig, as the app saves it (WidgetConfig.gridConfig in contracts.ts)."""

    datasource: Literal["pnl"] = "pnl"
    measures: list[str]
    groupBy: list[str] = Field(default_factory=list)
    filters: dict[str, list[str]] = Field(default_factory=dict)
    asOf: str | None = None


class ExplainQuery(BaseModel):
    book: str | None = None
    lines: list[dict[str, str]] | None = None
    asOf: str | None = None


class NewVersion(BaseModel):
    name: str = Field(min_length=1)
    widgets: list[dict]
    order: list[str]


@app.middleware("http")
async def trace(request: Request, call_next):
    """Same trace id as the agents (x-trace-id, set by mcp-pnl), and one log line per request."""
    bind_trace(request.headers.get("x-trace-id"))
    start = time.perf_counter()
    response = await call_next(request)
    ms = round((time.perf_counter() - start) * 1000)
    log.info("api.request", method=request.method, path=request.url.path, status=response.status_code, ms=ms)
    return response


@app.exception_handler(ValueError)
def business_error(request: Request, exc: ValueError) -> JSONResponse:
    """Unknown book, measure, filter...: the message reaches the caller (and the LLM, through MCP)."""
    log.warning("api.error", path=request.url.path, error=str(exc))
    return JSONResponse({"detail": str(exc)}, status_code=400)


@app.exception_handler(KeyError)
def not_found(request: Request, exc: KeyError) -> JSONResponse:
    return JSONResponse({"detail": exc.args[0]}, status_code=404)


@app.get("/api/semantic-layer")
def semantic_layer() -> dict:
    return store.semantic_layer()


def grain(config: GridConfig) -> list[str]:
    """Rows come at the book x trader grain: AG Grid groups them itself, and a selected line is one (book, trader).
    Totals are the sum of the rounded rows, so the grain decides the last cent."""
    return list(dict.fromkeys([*config.groupBy, "book", "trader"]))


@app.post("/api/compute")
def compute(config: GridConfig) -> dict:
    """The rows of one widget. Only the browser calls this route: rows never reach an agent."""
    return store.compute_pnl(config.measures, grain(config), config.filters, config.asOf)


@app.post("/api/totals")
def totals(config: GridConfig) -> dict:
    """What an agent may quote: one total per measure, the séance, and how many lines have no close.
    Same grain as /compute, so the agent quotes to the cent the total the widget shows."""
    result = store.compute_pnl(config.measures, grain(config), config.filters, config.asOf)
    return {"as_of": result["as_of"], "totals": result["totals"], "missing": len(result["missing"])}


@app.post("/api/explain")
def explain(query: ExplainQuery) -> dict:
    return store.pnl_explain(book=query.book, as_of=query.asOf, lines=query.lines)


@app.get("/api/library")
def library() -> list[dict]:
    return layouts.library()


@app.get("/api/layouts")
def all_layouts() -> list[dict]:
    return [layouts.summary(page) for page in layouts.LAYOUTS.values()]


@app.get("/api/layouts/{layout_id}")
def layout(layout_id: str) -> dict:
    if layout_id not in layouts.LAYOUTS:
        raise KeyError(f"page inconnue : {layout_id}")
    return layouts.summary(layouts.LAYOUTS[layout_id])


@app.get("/api/layouts/{layout_id}/versions/{number}")
def layout_version(layout_id: str, number: int) -> dict:
    return layouts.version(layout_id, number)


@app.post("/api/layouts/{layout_id}/versions")
def save_version(layout_id: str, body: NewVersion) -> dict:
    return {"version": layouts.save(layout_id, body.name, body.widgets, body.order)}


def main() -> None:
    setup_logging("app-api")
    log.info("api.start", dataset=settings.dataset, url=f"{settings.app_api_url}/api")
    uvicorn.run(app, host="127.0.0.1", port=settings.app_api_port, log_level="warning")


if __name__ == "__main__":
    main()
