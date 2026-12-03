"""MCP server: the agents' door to the app's backend (port 8102). It computes nothing: each tool is one HTTP call
to an aggregated route of app-api. No row-level tool, no free SQL: an LLM behind it only ever sees totals.
Called by the data agent (deterministic path and pnl_explainer). The trace id travels as x-trace-id.
"""

import time

import httpx
import uvicorn
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from py_common import bind_trace, get_logger, settings, setup_logging

log = get_logger()
mcp = MCPServer(
    "pnl",
    log_level="WARNING",
    instructions="Totaux de PnL (jour, MTD, YTD) et explication par facteurs. Montants en EUR.",
)


async def app_api(ctx: Context, tool: str, path: str, body: dict | None = None) -> dict:
    trace = (ctx.headers or {}).get("x-trace-id", "")
    bind_trace(trace)
    start = time.perf_counter()
    async with httpx.AsyncClient(base_url=settings.app_api_url, headers={"x-trace-id": trace}) as http:
        response = await (http.get(path) if body is None else http.post(path, json=body))
    ms = round((time.perf_counter() - start) * 1000)
    if response.status_code in (400, 404):  # a business error (unknown book...): its message reaches the caller
        log.warning("mcp.tool.error", tool=tool, error=response.json()["detail"], args=sorted(body or {}))
        raise ToolError(response.json()["detail"])
    response.raise_for_status()
    log.info("mcp.tool", tool=tool, ms=ms, args=sorted(body or {}))  # names only: lines carry traders
    return response.json()


@mcp.tool()
async def semantic_layer(ctx: Context) -> dict:
    """Liste les dimensions, mesures, valeurs connues (desks, books) et la plage de séances disponibles."""
    return await app_api(ctx, "semantic_layer", "/api/semantic-layer")


@mcp.tool()
async def pnl_totals(
    measures: list[str],
    group_by: list[str] | None = None,
    filters: dict[str, list[str]] | None = None,
    as_of: str | None = None,
    ctx: Context = None,
) -> dict:
    """Total du PnL par mesure (pnl_daily|pnl_mtd|pnl_ytd), au regroupement d'un widget (même arrondi que sa grille),
    filtres {dimension: [valeurs]}, séance AAAA-MM-JJ (par défaut la dernière). Renvoie aussi le nombre de lignes
    sans cours, qui rendent le total partiel."""
    body = {"measures": measures, "groupBy": group_by or [], "filters": filters or {}, "asOf": as_of}
    return await app_api(ctx, "pnl_totals", "/api/totals", body)


@mcp.tool()
async def pnl_explain(
    book: str | None = None,
    as_of: str | None = None,
    lines: list[dict[str, str]] | None = None,
    ctx: Context = None,
) -> dict:
    """Explique le PnL jour d'un book, ou des lignes exactes lines=[{book, trader}] : delta, gamma, vega, theta
    (sensibilités de la veille), nouveaux trades et part inexpliquée. as_of par défaut : dernière séance."""
    return await app_api(ctx, "pnl_explain", "/api/explain", {"book": book, "lines": lines, "asOf": as_of})


def main() -> None:
    setup_logging("mcp-pnl")
    log.info("mcp.start", url=settings.mcp_url, backend=settings.app_api_url)
    uvicorn.run(mcp.streamable_http_app(), host="127.0.0.1", port=settings.mcp_port, log_level="warning")


if __name__ == "__main__":
    main()
