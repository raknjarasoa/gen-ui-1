"""PnL data agent, exposed over A2A.

Two paths, chosen by the shape of the incoming A2A message:
  * a DataPart query {"measures", "dimensions", "filters", "as_of"}  -> deterministic: one MCP call, no LLM.
    The rows go back as an A2A DataPart and never enter any LLM context.
  * a DataPart {"explain": {"lines": [{book, trader}], "as_of"}}     -> deterministic explain of exact lines.
  * a text question ("pourquoi EQD-PAR-03 perd 2 M ?")             -> the `explainer` LLM agent, which may
    only use the small aggregated tools (semantic_layer, pnl_explain), never the row-level compute_pnl.
"""

import json
from collections.abc import AsyncGenerator
from contextvars import ContextVar
from pathlib import Path

from google.adk.a2a.converters.part_converter import (
    A2A_DATA_PART_END_TAG,
    A2A_DATA_PART_START_TAG,
    A2A_DATA_PART_TEXT_MIME_TYPE,
)
from google.adk.agents import BaseAgent, LlmAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event
from google.adk.tools.mcp_tool import McpToolset, StreamableHTTPConnectionParams
from google.genai import types
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client
from py_common import bind_trace, get_logger, settings
from py_common.llm import make_model

log = get_logger()
CASSETTES = Path(__file__).resolve().parents[2] / "cassettes"
current_trace: ContextVar[str] = ContextVar("current_trace", default="")


def read_data_part(content: types.Content | None) -> dict | None:
    """ADK hands an A2A DataPart over as a tagged inline blob: unwrap it back to a dict."""
    for part in (content.parts if content else None) or []:
        blob = part.inline_data
        if blob and blob.mime_type == A2A_DATA_PART_TEXT_MIME_TYPE and blob.data.startswith(A2A_DATA_PART_START_TAG):
            return json.loads(blob.data[len(A2A_DATA_PART_START_TAG) : -len(A2A_DATA_PART_END_TAG)])
    return None


def data_part(value: dict) -> types.Part:
    """The inverse: ADK turns this tagged blob into an A2A DataPart on the way out."""
    raw = json.dumps(value, default=str).encode()
    return types.Part(
        inline_data=types.Blob(
            mime_type=A2A_DATA_PART_TEXT_MIME_TYPE, data=A2A_DATA_PART_START_TAG + raw + A2A_DATA_PART_END_TAG
        )
    )


async def call_mcp(tool: str, args: dict) -> dict:
    # The trace id travels as an HTTP header so the MCP server logs it too.
    # The transport does not close a client it did not create: the outer `async with` does.
    async with (
        create_mcp_http_client(headers={"x-trace-id": current_trace.get()}) as http,
        Client(streamable_http_client(settings.mcp_url, http_client=http)) as mcp,
    ):
        result = await mcp.call_tool(tool, args)
    if result.is_error:
        raise ValueError(result.content[0].text if result.content else f"{tool} a échoué")
    return result.structured_content or json.loads(result.content[0].text)


async def compute_pnl(query: dict) -> dict:
    if "explain" in query:
        return await call_mcp("pnl_explain", {k: query["explain"].get(k) for k in ("lines", "as_of")})
    return await call_mcp("compute_pnl", {k: query.get(k) for k in ("measures", "dimensions", "filters", "as_of")})


explainer = LlmAgent(
    name="pnl_explainer",
    model=make_model(CASSETTES / "explainer.json"),
    description="Explique le PnL d'un book par facteurs de risque.",
    instruction=(
        "Tu es un analyste PnL. Pour expliquer le PnL d'un book, appelle pnl_explain(book, as_of). "
        "Réponds en français, en 3 phrases maximum, avec les montants EUR exacts des facteurs reçus. "
        "N'invente jamais un chiffre. Si le book est inconnu, appelle semantic_layer pour lister les books."
    ),
    tools=[
        McpToolset(
            connection_params=StreamableHTTPConnectionParams(url=settings.mcp_url),
            tool_filter=["semantic_layer", "pnl_explain"],  # compute_pnl (row level) is not offered to the LLM
            header_provider=lambda _ctx: {"x-trace-id": current_trace.get()},
        )
    ],
)


class PnlDataAgent(BaseAgent):
    async def _run_async_impl(self, ctx: InvocationContext) -> AsyncGenerator[Event]:
        trace = (ctx.run_config.custom_metadata or {}).get("a2a_metadata", {}).get("trace_id", "")
        current_trace.set(trace)
        bind_trace(trace)
        query = read_data_part(ctx.user_content)
        if query is not None:
            log.info("a2a.task", path="compute (sans LLM)", query=query)
            try:
                result = await compute_pnl(query)
            except ValueError as exc:  # a business error goes back as data, so the caller can tell the user why
                log.warning("a2a.task.rejected", error=str(exc))
                result = {"erreur": str(exc)}
            log.info("a2a.artifact", rows=len(result.get("rows", [])), totals=result.get("totals", result.get("total")))
            yield Event(
                author=self.name,
                invocation_id=ctx.invocation_id,
                branch=ctx.branch,
                content=types.Content(role="model", parts=[data_part(result)]),
            )
            return
        log.info("a2a.task", path="explain (LLM)")
        async for event in explainer.run_async(ctx):
            yield event


root_agent = PnlDataAgent(
    name="pnl_data_agent",
    description="Calcule le PnL (jour, MTD, YTD) par desk, book, trader, et explique les pertes par facteurs.",
    sub_agents=[explainer],
)
