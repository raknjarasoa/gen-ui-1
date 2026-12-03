from mcp_pnl.server import mcp


async def test_only_aggregated_tools_are_offered():
    """No row-level tool: whatever LLM sits behind this server can only ever read totals."""
    assert {t.name for t in await mcp.list_tools()} == {"semantic_layer", "pnl_totals", "pnl_explain"}
