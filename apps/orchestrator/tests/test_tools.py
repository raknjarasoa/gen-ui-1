"""Every tool on the shared example AgentState (libs/contracts/agent-state.example.json), refusals included.
A2A and app-api are faked: these tests only check what the tools read, refuse, return and queue."""

import json
from types import SimpleNamespace

import pytest
from ag_ui.core import RunAgentInput
from orchestrator import agent, agent_state, app_api, browser_tools, main
from py_common.config import REPO_ROOT

EXAMPLE = json.loads((REPO_ROOT / "libs" / "contracts" / "agent-state.example.json").read_text())
LIBRARY = [
    {
        "ref": "pnl-ytd-desk",
        "title": "PnL YTD par desk",
        "config": {
            "title": "PnL YTD par desk",
            "visual": {"type": "chart", "display": "chart", "chartType": "column", "presentation": {}},
            "gridConfig": {
                "datasource": "pnl",
                "measures": ["pnl_ytd"],
                "groupBy": ["desk"],
                "filters": {},
                "asOf": None,
            },
        },
    }
]
PAGES = [{"kind": "cockpit", "id": "eqd"}, {"kind": "vue", "id": "pnl-desk"}]
EXPLAIN = {
    "book": "EQ-PAR-01 / Alice",
    "as_of": "2026-11-27",
    "total": 130.0,
    "factors": [{"factor": "delta", "label": "Delta", "pnl": 120.0}],
    "missing_lines": 0,
}


@pytest.fixture
def ctx(monkeypatch):
    """A fresh run on the example state, and the A2A / app-api calls it makes."""
    calls = []

    async def ask(payload, trace_id):
        calls.append(payload)
        if isinstance(payload, str):
            return {"data": [], "text": "Le vega explique la perte.", "tool_results": {"pnl_explain": EXPLAIN}}
        if "explain" in payload:
            return {"data": [EXPLAIN], "text": "", "tool_results": {}}
        return {"data": [{"as_of": "2026-11-27", "totals": {"pnl_daily": 210.0}, "missing": 1}], "text": ""}

    async def get(path, trace_id):
        return {"/library": LIBRARY, "/layouts": PAGES}[path]

    monkeypatch.setattr(agent, "ask_data_agent", ask)
    monkeypatch.setattr(app_api, "get", get)
    agent_state.start("t", json.loads(json.dumps(EXAMPLE)), "r_1")
    return SimpleNamespace(session=SimpleNamespace(id="t"), calls=calls)


def deltas(ctx) -> list[list[dict]]:
    return agent_state.drain(agent_state.RUNS[ctx.session.id])


def op(path: str, value=None, kind: str = "replace") -> agent.PatchOp:
    return agent.PatchOp(op=kind, path=path, value=value)


def test_find_widgets(ctx):
    assert [w["id"] for w in agent.find_widgets("MTD", ctx)["widgets"]] == ["w-3"]
    assert agent.find_widgets("", ctx)["total"] == 2
    assert agent.find_widgets("VaR", ctx) == {"widgets": [], "total": 0}


async def test_search_library(ctx):
    assert (await agent.search_library("ytd", ctx))["entrées"] == [{"ref": "pnl-ytd-desk", "titre": "PnL YTD par desk"}]


async def test_get_totals_asks_the_data_agent_for_the_widget_intent(ctx):
    assert await agent.get_totals("w-12", ctx) == {
        "séance": "27/11/2026",
        "totaux": {"pnl_daily": 210.0},
        "lignes_sans_cours": 1,
    }
    w = EXAMPLE["widgets"]["w-12"]["wizard"]
    assert ctx.calls == [
        {"measures": w["measures"], "group_by": w["groupBy"], "filters": w["filters"], "as_of": w["asOf"]}
    ]
    assert "erreur" in await agent.get_totals("w-99", ctx)


def test_update_widgets_sends_one_tested_delta_per_widget(ctx):
    ops = [op("/display", "grid"), op("/wizard/chartType", "bar")]
    assert agent.update_widgets(["w-12"], ops, ctx) == {"modifiés": ["w-12"]}
    assert deltas(ctx) == [
        [
            {"op": "test", "path": "/widgets/w-12/rev", "value": 4},
            {"op": "replace", "path": "/widgets/w-12/display", "value": "grid"},
            {"op": "replace", "path": "/widgets/w-12/wizard/chartType", "value": "bar"},
        ]
    ]


def test_two_tools_on_the_same_widget_both_pass(ctx):
    """Agent patches never bump rev: the second delta tests the same rev as the first."""
    agent.update_widgets(["w-12"], [op("/presentation/legend", "none")], ctx)
    agent.update_widgets(["w-12"], [op("/presentation/dataLabels", True)], ctx)
    assert [d[0] for d in deltas(ctx)] == [{"op": "test", "path": "/widgets/w-12/rev", "value": 4}] * 2


@pytest.mark.parametrize(
    ("ids", "ops", "error"),
    [
        (["w-12"], [op("/rev", 9)], "chemins interdits"),  # rev belongs to the user
        (["w-3"], [op("/display", "chart")], "table"),  # a table has no chart
        (["w-12"], [op("/wizard/groupBy", ["trader"])], "presentation cite"),  # tooltip names desk, now unknown
        (["w-12"], [op("/presentation/yAxis/format", "usd")], "format"),
        (["w-99"], [op("/display", "grid")], "inconnu"),
    ],
)
def test_update_widgets_refuses_and_queues_nothing(ctx, ids, ops, error):
    result = agent.update_widgets(ids, ops, ctx)
    assert result["modifiés"] == [] and error in result["erreur"]
    assert deltas(ctx) == []


async def test_add_widget_from_the_library_or_from_a_wizard(ctx):
    added = (await agent.add_widget(ctx, ref="pnl-ytd-desk"))["id"]
    [delta] = deltas(ctx)
    assert delta[0]["path"] == f"/widgets/{added}" and delta[0]["value"]["wizard"]["measures"] == ["pnl_ytd"]
    assert delta[1] == {"op": "add", "path": "/order/-", "value": added}

    wizard = {"type": "chart", "measures": ["pnl_daily"], "groupBy": ["book"], "filters": {"desk": ["Equity Cash"]}}
    created = (await agent.add_widget(ctx, wizard=wizard))["id"]
    assert deltas(ctx)[0][0]["value"] == {
        "rev": 0,
        "display": "chart",
        "wizard": {**wizard, "datasource": "pnl"},
        "presentation": {},
    }
    assert created != added


async def test_add_widget_refusals(ctx):
    assert "erreur" in await agent.add_widget(ctx)
    assert "ref inconnue" in (await agent.add_widget(ctx, ref="nope"))["erreur"]
    assert (
        "measures"
        in (await agent.add_widget(ctx, wizard={"type": "chart", "measures": [], "groupBy": ["desk"]}))["erreur"]
    )
    assert deltas(ctx) == []


def test_remove_widgets(ctx):
    assert agent.remove_widgets(["w-3"], ctx) == {"retirés": ["w-3"]}
    assert deltas(ctx) == [
        [
            {"op": "test", "path": "/widgets/w-3/rev", "value": 1},
            {"op": "test", "path": "/order/0", "value": "w-3"},
            {"op": "remove", "path": "/widgets/w-3"},
            {"op": "remove", "path": "/order/0"},
        ]
    ]
    assert "inconnus" in agent.remove_widgets(["w-99"], ctx)["erreur"]


async def test_explain_selection_never_names_the_lines(ctx):
    result = await agent.explain_selection(ctx)
    assert result == {
        "lignes": 1,
        "séance": "27/11/2026",
        "total": 130.0,
        "facteurs": {"delta": 120.0},
        "lignes_sans_cours": 0,
    }
    assert ctx.calls == [{"explain": {"lines": [{"book": "EQ-PAR-01", "trader": "Alice"}], "as_of": None}}]
    [[explain]] = deltas(ctx)
    assert explain["path"] == "/explain" and "Alice" not in json.dumps(explain)
    agent_state.RUNS["t"].state["selection"] = []
    assert "aucune ligne" in (await agent.explain_selection(ctx))["erreur"]


async def test_explain_pnl_draws_the_factors(ctx):
    result = await agent.explain_pnl("pourquoi EQ-PAR-01 ?", ctx)
    assert result["explication"] == "Le vega explique la perte."
    assert deltas(ctx)[0][0]["value"]["factors"] == EXPLAIN["factors"]


async def test_browser_tools_are_checked_then_asked(ctx):
    assert await browser_tools.open_page("cockpit", "eqd", ctx) == browser_tools.ASKED
    assert "page inconnue" in (await browser_tools.open_page("cockpit", "rates", ctx))["erreur"]
    assert browser_tools.open_widget_wizard(ctx, id="w-12") == browser_tools.ASKED
    assert "erreur" in browser_tools.open_widget_wizard(ctx, wizard={"type": "pie"})
    assert browser_tools.save_layout("clôture", ctx) == browser_tools.ASKED
    assert browser_tools.export_csv("w-3", ctx) == browser_tools.ASKED
    assert "grille" in browser_tools.export_csv("w-12", ctx)["erreur"]  # shown as a chart
    assert deltas(ctx) == []  # C tools change nothing in the state


def test_the_llm_reads_counts_and_conflicts_never_the_selection():
    run_input = RunAgentInput(
        thread_id="t",
        run_id="r",
        state=EXAMPLE,
        messages=[{"id": "m", "role": "user", "content": "explique ma sélection"}],
        tools=[],
        context=[],
        forwarded_props={},
    )
    text = main.user_text(run_input, EXAMPLE)
    assert "1 ligne(s) sélectionnée(s)" in text and "w-3" in text and "page cockpit eqd" in text
    assert "Alice" not in text and "EQ-PAR-01" not in text
