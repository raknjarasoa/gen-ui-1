from contracts.view_spec import ViewSpec
from orchestrator import render

DATA = {
    "as_of": "2026-11-27",
    "rows": [{"book": "B1", "pnl_daily": 1.0}],
    "totals": {"pnl_daily": 1.0},
    "missing": [],
    "meta": {"currency": "EUR", "labels": {}},
}


def kinds(messages):
    return [next(k for k in m if k != "version") for m in messages]


def test_first_render_creates_the_surface():
    msgs = render.main_surface(ViewSpec(measures=["pnl_daily"]), DATA, created=False, views_changed=True)
    assert kinds(msgs) == ["createSurface", "updateComponents", "updateDataModel"]
    assert {m["version"] for m in msgs} == {"v0.9.1"}


def test_data_only_update_is_one_root_message():
    msgs = render.main_surface(ViewSpec(measures=["pnl_daily"]), DATA, created=True, views_changed=False)
    assert kinds(msgs) == ["updateDataModel"]
    body = msgs[0]["updateDataModel"]
    assert body["path"] == "/" and {"view", "rows", "totals"} <= body["value"].keys()


def test_component_ids_are_stable_and_bound_to_the_data_model():
    comps = render.view_components(ViewSpec(measures=["pnl_daily"], views=["grid", "kpi"]))
    assert comps[0] == {"id": "root", "component": "Column", "children": ["title", "grid", "kpi"]}
    grid = next(c for c in comps if c["id"] == "grid")
    assert grid["rows"] == {"path": "/rows"}  # rows are bound, never copied into props


def test_title_uses_a_french_date():
    msgs = render.main_surface(ViewSpec(measures=["pnl_daily"]), DATA, created=True, views_changed=False)
    assert msgs[0]["updateDataModel"]["value"]["title"].endswith("27/11/2026")


def test_partial_explain_says_so_in_its_title():
    explain = {"book": "EQ-PAR-03", "as_of": "2026-11-27", "factors": [], "total": 10, "missing_lines": 1}
    title = render.explain_surface(explain, created=True)[0]["updateDataModel"]["value"]["title"]
    assert title.endswith("partiel : 1 ligne(s) sans cours exclue(s)")


def test_a_pie_with_a_loss_is_drawn_as_columns():
    pie = ViewSpec(measures=["pnl_daily"], groupBy=["book"], chart={"type": "pie", "x": "book", "y": "pnl_daily"})
    rows = [{"book": "A", "pnl_daily": 30.0}, {"book": "B", "pnl_daily": 20.0}, {"book": "B", "pnl_daily": -45.0}]
    assert render.drawable(pie, rows).chart.type == "column"  # B = -25
    assert render.drawable(pie, rows[:2]).chart.type == "pie"
