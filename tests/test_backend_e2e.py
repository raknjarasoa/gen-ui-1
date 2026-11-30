"""Backend end-to-end: the three real services (MCP, A2A data agent, AG-UI orchestrator) in replay mode.

Covers the plan's pass criteria on the hand-checkable fixture:
  AG-UI -> A2A -> MCP, KPI/grid/chart share the same 210 EUR, a second turn patches the same surface,
  a selection stays explainable, the trace id reaches every service, and no LLM ever sees a row.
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

ROOT = Path(__file__).resolve().parents[1]
PORTS = {"orchestrator": 8200, "data_agent": 8201, "mcp": 8202}  # not the dev ports, so both can run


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
        "MCP_URL": f"http://127.0.0.1:{PORTS['mcp']}/mcp",
        "DATA_AGENT_URL": f"http://127.0.0.1:{PORTS['data_agent']}",
    }
    procs = []
    for name, module in [("mcp", "mcp_pnl.server"), ("data", "data_agent.main"), ("orch", "orchestrator.main")]:
        log = open(tmp / f"{name}.log", "w")
        procs.append(subprocess.Popen([sys.executable, "-m", module], env=env, stdout=log, stderr=log, cwd=ROOT))
        if name == "mcp":
            time.sleep(2)  # the data agent lists the MCP tools at start-up
    try:
        for _ in range(60):
            try:
                httpx.get(f"http://127.0.0.1:{PORTS['orchestrator']}/health").raise_for_status()
                httpx.get(f"http://127.0.0.1:{PORTS['data_agent']}/.well-known/agent-card.json").raise_for_status()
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


def agui(text: str, thread: str, **extra) -> tuple[str, list[dict]]:
    run_id = "r_" + uuid.uuid4().hex[:8]
    body = {
        "threadId": thread,
        "runId": run_id,
        "state": {},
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


def test_selection_is_explainable_and_traced(services):
    agui("PnL d'hier par desk", "t-explain")
    selection = [{"description": "Lignes sélectionnées", "value": json.dumps([{"book": "EQ-PAR-01"}])}]
    run_id, events = agui("Explique ma sélection", "t-explain", context=selection)
    explain = next(m for m in a2ui(events) if m.get("updateDataModel", {}).get("surfaceId") == "explain")
    factors = {f["factor"]: f["pnl"] for f in explain["updateDataModel"]["value"]["factors"]}
    assert factors["delta"] == 200 and factors["new_trades"] == 10 and factors["unexplained"] == 0
    text = "".join(e["delta"] for e in events if e["type"] == "TEXT_MESSAGE_CONTENT")
    assert "210" in text
    for log in ("orch.log", "data.log", "mcp.log"):  # one trace id across AG-UI, A2A and MCP
        assert f"trace_id={run_id}" in (services / log).read_text(), log


def test_no_row_ever_reaches_an_llm(services):
    agui("PnL d'hier par desk", "t-sentinel")
    agui("groupe par trader et ajoute le MTD", "t-sentinel")  # the sentinel trader is now a grid row
    requests = (services / "llm-requests.jsonl").read_text()
    assert requests.count("\n") > 5
    assert "SENTINEL" not in requests
