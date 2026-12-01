"""MCP server: business tools only (no free SQL), so an LLM cannot write a wrong join on financial figures."""

import time

import uvicorn
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from py_common import bind_trace, get_logger, settings, setup_logging
from py_common.config import REPO_ROOT

from mcp_pnl.pnl import PnlStore

log = get_logger()
store = PnlStore(REPO_ROOT / "data" / settings.dataset)
mcp = MCPServer(
    "pnl",
    log_level="WARNING",
    instructions="Calcul du PnL (jour, MTD, YTD) et explication par facteurs. Montants en EUR.",
)


def _logged(ctx: Context, tool: str, fn, **args):
    bind_trace((ctx.headers or {}).get("x-trace-id"))
    start = time.perf_counter()
    try:
        result = fn(**args)
        log.info(
            "mcp.tool",
            tool=tool,
            ms=round((time.perf_counter() - start) * 1000),
            args=args,
            rows=len(result.get("rows", [])) if isinstance(result, dict) else None,
        )
        return result
    except ValueError as exc:  # a business error (unknown book, no position...): its message reaches the caller
        log.warning("mcp.tool.error", tool=tool, error=str(exc), args=args)
        raise ToolError(str(exc)) from exc
    except Exception as exc:
        log.warning("mcp.tool.error", tool=tool, error=str(exc), args=args)
        raise


@mcp.tool()
def semantic_layer(ctx: Context) -> dict:
    """Liste les dimensions, mesures, valeurs connues (desks, books) et la plage de séances disponibles."""
    return _logged(ctx, "semantic_layer", store.semantic_layer)


@mcp.tool()
def compute_pnl(
    measures: list[str],
    dimensions: list[str],
    filters: dict[str, list[str]] | None = None,
    as_of: str | None = None,
    ctx: Context = None,
) -> dict:
    """PnL agrégé. measures: pnl_daily|pnl_mtd|pnl_ytd. dimensions: business_line|desk|book|trader|instrument.
    filters: {dimension: [valeurs]}. as_of: AAAA-MM-JJ, par défaut la dernière séance."""
    return _logged(
        ctx, "compute_pnl", store.compute_pnl, measures=measures, dimensions=dimensions, filters=filters, as_of=as_of
    )


@mcp.tool()
def pnl_explain(
    book: str | None = None,
    as_of: str | None = None,
    lines: list[dict[str, str]] | None = None,
    ctx: Context = None,
) -> dict:
    """Explique le PnL jour d'un book, ou des lignes exactes lines=[{book, trader}] : delta, gamma, vega, theta
    (sensibilités de la veille), nouveaux trades et part inexpliquée. as_of par défaut : dernière séance."""
    return _logged(ctx, "pnl_explain", store.pnl_explain, book=book, as_of=as_of, lines=lines)


def main() -> None:
    setup_logging("mcp-pnl")
    log.info("mcp.start", dataset=settings.dataset, url=settings.mcp_url)
    uvicorn.run(mcp.streamable_http_app(), host="127.0.0.1", port=settings.mcp_port, log_level="warning")


if __name__ == "__main__":
    main()
