"""Backend end-to-end: the four real services (app-api, MCP, A2A data agent, AG-UI orchestrator), LLM in replay.

On the hand-checkable fixture: a question becomes the expected STATE_DELTA events, the totals the agent quotes are
right, the trace id reaches every service, and the sentinel trader leaves /api/compute but no prompt, tool result,
STATE_DELTA or agent log.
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
from orchestrator.app_api import wizard_from_config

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


def page_state(page_id: str, **extra) -> dict:
    """The AgentState the browser would send for a freshly opened page (agent.service.ts projects the same way)."""
    saved = httpx.get(f"http://127.0.0.1:{PORTS['app_api']}/api/layouts/{page_id}/versions/1").json()
    widgets = {c["id"]: {"rev": 1, **wizard_from_config(c)} for c in saved["widgets"]}
    kind = "vue" if len(widgets) == 1 else "cockpit"
    page = {"kind": kind, "id": page_id, "version": 1, "dirty": False}
    return {"page": page, "widgets": widgets, "order": saved["order"], "selection": [], "conflicts": [], **extra}


def deltas(events: list[dict]) -> list[list[dict]]:
    return [e["delta"] for e in events if e["type"] == "STATE_DELTA"]


def text_of(events: list[dict]) -> str:
    return "".join(e["delta"] for e in events if e["type"] == "TEXT_MESSAGE_CONTENT")


def test_switch_to_chart_by_trader(services):
    _, events = agui("passe en graphique, par trader", "t-vue", state=page_state("pnl-desk"))
    [delta] = deltas(events)  # one widget, one event, tested on its rev
    assert delta[0] == {"op": "test", "path": "/widgets/w-1/rev", "value": 1}
    assert {"op": "replace", "path": "/widgets/w-1/display", "value": "chart"} in delta
    assert {"op": "replace", "path": "/widgets/w-1/wizard/groupBy/0", "value": "trader"} in delta


def test_add_from_the_library_and_remove_the_mtd_widgets(services):
    _, events = agui(
        "ajoute le PnL YTD par desk depuis la bibliothèque et retire les widgets MTD", "t-add", state=page_state("eqd")
    )
    [added] = [d for d in deltas(events) if d[0]["op"] == "add"]
    assert added[0]["value"]["wizard"]["measures"] == ["pnl_ytd"] and added[1]["path"] == "/order/-"
    removed = [op["path"] for d in deltas(events) for op in d if op["op"] == "remove" and "/widgets/" in op["path"]]
    assert removed == [f"/widgets/{w}" for w in ("w-2", "w-5", "w-8")]


def test_create_a_widget_like_the_wizard(services):
    _, events = agui(
        "crée un graphique en barres du PnL jour par book, Equity Cash seulement", "t-new", state=page_state("eqd")
    )
    [[add, order]] = deltas(events)
    expected = {"type": "chart", "measures": ["pnl_daily"], "groupBy": ["book"], "filters": {"desk": ["Equity Cash"]}}
    assert expected.items() <= add["value"]["wizard"].items() and add["value"]["wizard"]["chartType"] == "bar"


def test_presentation_on_several_widgets(services):
    _, events = agui(
        "dans les tooltips, montre le desk et le PnL en k€ ; axe Y à partir de 0", "t-pres", state=page_state("eqd")
    )
    assert [d[0]["path"] for d in deltas(events)] == ["/widgets/w-1/rev", "/widgets/w-4/rev"]  # one event per widget
    assert {"op": "add", "path": "/widgets/w-4/presentation/yAxis", "value": {"min": 0.0}} in deltas(events)[1]


def test_quoted_totals_are_the_widget_totals(services):
    _, events = agui("combien fait le PnL jour par desk ?", "t-totals", state=page_state("pnl-desk"))
    assert "195 EUR" in text_of(events)  # Equity Cash, Erin excluded (no close): data/fixture/README.md


def test_selection_is_explained_exactly_and_traced(services):
    lines = [{"book": "EQ-PAR-01", "trader": "Alice"}, {"book": "EQ-PAR-01", "trader": "Bob"}]
    run_id, events = agui("Explique ma sélection", "t-explain", state=page_state("eqd", selection=lines))
    [[explain]] = deltas(events)
    factors = {f["factor"]: f["pnl"] for f in explain["value"]["factors"]}
    assert explain["path"] == "/explain" and explain["value"]["total"] == 210
    assert factors["delta"] == 200 and factors["new_trades"] == 10 and factors["unexplained"] == 0
    assert "210 EUR" in text_of(events)
    for log in ("orch.log", "data.log", "mcp.log", "api.log"):  # one trace id across AG-UI, A2A, MCP and the backend
        assert f"trace_id={run_id}" in (services / log).read_text(), log


def test_browser_tools_are_checked_by_the_server(services):
    _, events = agui("ouvre le cockpit rates", "t-c", state=page_state("eqd"))
    assert "page inconnue" in text_of(events) and not deltas(events)
    _, events = agui("exporte ce tableau", "t-c", state=page_state("eqd"))  # eqd's w-1 is a chart: refused
    assert "grille" in text_of(events)
    _, events = agui("ouvre le cockpit stress", "t-c", state=page_state("pnl-desk"))
    assert any(e["type"] == "TOOL_CALL_RESULT" and "demandé au navigateur" in e["content"] for e in events)


def test_no_row_ever_reaches_an_llm(services):
    log = services / "llm-requests.jsonl"
    offset = log.stat().st_size if log.exists() else 0
    rows = httpx.post(
        f"http://127.0.0.1:{PORTS['app_api']}/api/compute", json={"measures": ["pnl_daily"], "groupBy": ["desk"]}
    )
    assert "SENTINEL" in rows.text  # the sentinel trader is a row the browser gets...
    selection = [{"book": "EQ-PAR-03", "trader": "Zoe-SENTINEL-7f3a"}]
    state = page_state("pnl-desk", selection=selection)
    seen = []
    for question in ("combien fait le PnL jour par desk ?", "passe en graphique, par trader", "Explique ma sélection"):
        _, events = agui(question, "t-sentinel", state=state)
        seen += events
    assert deltas(seen)[-1][0]["value"]["total"] == 10  # ...and the selected, explained line
    with open(log, encoding="utf-8") as f:
        f.seek(offset)
        requests = f.read()
    assert requests.count("\n") >= 6  # model calls happened...
    assert "SENTINEL" not in requests  # ...but no prompt and no tool result ever contained it
    assert "SENTINEL" not in json.dumps([e for e in seen if e["type"] in ("STATE_DELTA", "TOOL_CALL_RESULT")])
    for agent_log in ("orch.log", "data.log"):
        assert "SENTINEL" not in (services / agent_log).read_text(), agent_log
