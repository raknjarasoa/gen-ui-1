"""Backend end-to-end: the three real services (MCP, A2A data agent, AG-UI orchestrator) in replay mode.

Covers the plan's pass criteria on the hand-checkable fixture:
  AG-UI -> A2A -> MCP, KPI/grid/chart share the same 210 EUR, a second turn patches the same surface,
  an explanation covers exactly the selected rows, the trace id reaches every service, and no LLM ever sees a row.
"""

import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

ROOT = Path(__file__).resolve().parents[1]
PORTS = {"orchestrator": 8200, "data_agent": 8201, "mcp": 8202, "app_api": 8203}  # not the dev ports, so both can run


@pytest.fixture(scope="module")
def services(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("e2e")
    env = {
        **os.environ,
        "LLM_MODE": "replay",
        "DATASET": "fixture",
        "REPLAY_REQUEST_LOG": str(tmp / "llm-requests.jsonl"),
        "ORCHESTRATOR_PORT": str(PORTS["orchestrator"]),
        "DATA_AGENT_PORT": str(PORTS["data_agent"]),
        "MCP_PORT": str(PORTS["mcp"]),
        "APP_API_PORT": str(PORTS["app_api"]),
        "APP_API_URL": f"http://127.0.0.1:{PORTS['app_api']}",
        "MCP_URL": f"http://127.0.0.1:{PORTS['mcp']}/mcp",
        "DATA_AGENT_URL": f"http://127.0.0.1:{PORTS['data_agent']}",
    }
    procs = []
    services = [
        ("api", "app_api.main"),
        ("mcp", "mcp_pnl.server"),
        ("data", "data_agent.main"),
        ("orch", "orchestrator.main"),
    ]
    for name, module in services:
        log = open(tmp / f"{name}.log", "w")
        procs.append(subprocess.Popen([sys.executable, "-m", module], env=env, stdout=log, stderr=log, cwd=ROOT))
        if name == "mcp":
            time.sleep(2)  # the data agent lists the MCP tools at start-up
    try:
        for _ in range(60):
            try:
                httpx.get(f"http://127.0.0.1:{PORTS['orchestrator']}/health").raise_for_status()
                httpx.get(f"http://127.0.0.1:{PORTS['data_agent']}/.well-known/agent-card.json").raise_for_status()
                httpx.get(f"http://127.0.0.1:{PORTS['app_api']}/api/layouts").raise_for_status()
                break
            except httpx.HTTPError:
                time.sleep(0.5)
        else:
            pytest.fail("services did not start: " + (tmp / "orch.log").read_text())
        yield tmp
    finally:
        for p in procs:
            p.terminate()
            p.wait(10)


async def test_mcp_is_a_facade_of_app_api(services):
    """The fixture's 210 EUR, read by the browser's route (/api/compute) and by the agents' door (MCP)."""
    query = {"measures": ["pnl_daily"], "groupBy": ["book"], "filters": {"book": ["EQ-PAR-01"]}}
    rows = httpx.post(f"http://127.0.0.1:{PORTS['app_api']}/api/compute", json=query).json()
    async with Client(streamable_http_client(f"http://127.0.0.1:{PORTS['mcp']}/mcp")) as mcp:
        args = {"measures": ["pnl_daily"], "group_by": ["book"], "filters": {"book": ["EQ-PAR-01"]}}
        result = await mcp.call_tool("pnl_totals", args)
    totals = result.structured_content or json.loads(result.content[0].text)
    assert rows["totals"] == totals["totals"] == {"pnl_daily": 210}
    assert "rows" not in totals  # the agents' door only gives totals


def agui(text: str, thread: str, **extra) -> tuple[str, list[dict]]:
    run_id = "r_" + uuid.uuid4().hex[:8]
    body = {
        "threadId": thread,
        "runId": run_id,
        "state": extra.get("state", {}),
        "tools": [],
        "context": extra.get("context", []),
        "forwardedProps": extra.get("forwarded", {}),
        "messages": [{"id": "m", "role": "user", "content": text}],
    }
    events = []
    with httpx.stream("POST", f"http://127.0.0.1:{PORTS['orchestrator']}/agui", json=body, timeout=60) as r:
        for line in r.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    assert events[-1]["type"] == "RUN_FINISHED", events[-1]
    return run_id, events


def a2ui(events: list[dict]) -> list[dict]:
    return [m for e in events if e["type"] == "CUSTOM" and e["name"] == "a2ui" for m in e["value"]["messages"]]


def test_first_view_book_210(services):
    _, events = agui("PnL du book EQ-PAR-01 par trader", "t-first")
    msgs = a2ui(events)
    assert [next(k for k in m if k != "version") for m in msgs] == [
        "createSurface",
        "updateComponents",
        "updateDataModel",
    ]
    assert all(m["version"] == "v0.9.1" for m in msgs)
    model = msgs[-1]["updateDataModel"]
    assert model["path"] == "/"
    assert model["value"]["totals"] == {"pnl_daily": 210}
    assert {r["trader"]: r["pnl_daily"] for r in model["value"]["rows"]} == {"Alice": 130, "Bob": 80}
    kpi = next(c for c in msgs[1]["updateComponents"]["components"] if c["id"] == "kpi")
    assert kpi["totals"] == {"path": "/totals"}  # the KPI reads the same totals as the grid and chart


def test_second_turn_patches_same_surface(services):
    agui("PnL d'hier par desk", "t-patch")
    _, events = agui("groupe par trader et ajoute le MTD", "t-patch")
    msgs = a2ui(events)
    assert len(msgs) == 1 and "updateDataModel" in msgs[0]  # same views: data only, one message
    value = msgs[0]["updateDataModel"]["value"]
    assert value["view"]["groupBy"] == ["trader"] and value["view"]["measures"] == ["pnl_daily", "pnl_mtd"]
    assert set(value["totals"]) == {"pnl_daily", "pnl_mtd"} and value["totals"]["pnl_daily"] == 195

    _, events = agui("ajoute un graphique", "t-patch")  # views unchanged (already all three): data only
    _, events = agui("tableau seul", "t-patch")
    comps = next(m for m in a2ui(events) if "updateComponents" in m)["updateComponents"]["components"]
    assert comps[0] == {"id": "root", "component": "Column", "children": ["title", "grid"]}


def test_drill_action_needs_no_llm(services):
    agui("PnL d'hier par desk", "t-drill")
    before = (services / "llm-requests.jsonl").read_text().count("\n")
    _, events = agui(
        "",
        "t-drill",
        forwarded={"a2uiAction": {"name": "drill", "context": {"dimension": "desk", "value": "Equity Cash"}}},
    )
    value = a2ui(events)[-1]["updateDataModel"]["value"]
    assert value["view"]["groupBy"] == ["book"] and value["view"]["filters"] == {"desk": ["Equity Cash"]}
    assert (services / "llm-requests.jsonl").read_text().count("\n") == before


def explained(events: list[dict]) -> dict:
    return next(
        m["updateDataModel"]["value"]
        for m in a2ui(events)
        if m.get("updateDataModel", {}).get("surfaceId") == "explain"
    )


def text_of(events: list[dict]) -> str:
    return "".join(e["delta"] for e in events if e["type"] == "TEXT_MESSAGE_CONTENT")


def selection(*keys: tuple[str, str]) -> dict:
    """AG-UI state as the browser sends it: the selected grid rows (code reads it, the LLM does not)."""
    return {"selection": [{"book": b, "trader": t, "pnl_daily": 1} for b, t in keys]}


def test_selection_is_explainable_and_traced(services):
    agui("PnL d'hier par desk", "t-explain")
    state = selection(("EQ-PAR-01", "Alice"), ("EQ-PAR-01", "Bob"))
    run_id, events = agui("Explique ma sélection", "t-explain", state=state)
    factors = {f["factor"]: f["pnl"] for f in explained(events)["factors"]}
    assert factors["delta"] == 200 and factors["new_trades"] == 10 and factors["unexplained"] == 0
    assert "210" in text_of(events)
    for log in ("orch.log", "data.log", "mcp.log", "api.log"):  # one trace id across AG-UI, A2A, MCP and the backend
        assert f"trace_id={run_id}" in (services / log).read_text(), log


def test_explain_covers_exactly_the_selected_lines(services):
    agui("PnL d'hier par desk", "t-exact")
    _, events = agui("Explique ma sélection", "t-exact", state=selection(("EQ-PAR-01", "Alice")))
    assert explained(events)["total"] == 130 and "130 EUR" in text_of(events)
    _, events = agui("Explique ma sélection", "t-exact", state=selection(("EQ-PAR-01", "Bob"), ("EQ-PAR-02", "Dave")))
    assert explained(events)["total"] == 35  # 80 - 45, across two books


def test_failed_tools_are_reported_not_confirmed(services):
    _, events = agui("tableau seul", "t-fresh")  # no view yet: patch_view refuses
    assert "aucune vue affichée" in text_of(events) and not a2ui(events)
    _, events = agui("Exporte en CSV", "t-fresh")
    assert "aucune grille affichée" in text_of(events)


def test_no_row_ever_reaches_an_llm(services):
    log = services / "llm-requests.jsonl"
    offset = log.stat().st_size if log.exists() else 0
    _, events = agui("PnL d'hier par desk", "t-sentinel")
    _, events = agui("groupe par trader et ajoute le MTD", "t-sentinel")
    rows = a2ui(events)[-1]["updateDataModel"]["value"]["rows"]
    assert any("SENTINEL" in r["trader"] for r in rows)  # the sentinel trader is a grid row...
    _, events = agui("Explique ma sélection", "t-sentinel", state=selection(("EQ-PAR-03", "Zoe-SENTINEL-7f3a")))
    assert "SENTINEL" in explained(events)["title"]  # ...and the selected, explained one
    with open(log, encoding="utf-8") as f:
        f.seek(offset)
        requests = f.read()
    assert requests.count("\n") >= 6  # 2 model calls per question: tool call, then answer
    assert "SENTINEL" not in requests  # ...but no LLM request ever contained it
