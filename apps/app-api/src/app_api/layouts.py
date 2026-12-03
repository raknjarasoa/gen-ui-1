"""Saved layouts and the widget library: the app's own data, served by main.py to the browser.

A page (a Vue = one widget, a Cockpit = many) has numbered versions; version 1 is the seed in seed/layouts/.
The 'stress' cockpit is generated (200 widgets). Unsaved changes live only in the browser (LayoutStore).
shortcut: in memory, lost on restart; a real app keeps versions in its database.
"""

import datetime as dt
import itertools
import json
from pathlib import Path

SEED = Path(__file__).resolve().parents[2] / "seed"
LAYOUTS: dict[str, dict] = {}  # id -> {id, kind, title, versions: [{version, name, savedAt, widgets, order}]}


def _widget(i: int, measure: str, dim: str, chart_type: str, display: str) -> dict:
    labels = {"pnl_daily": "PnL jour", "pnl_mtd": "PnL MTD", "pnl_ytd": "PnL YTD"}
    return {
        "id": f"w-{i}",
        "title": f"#{i} {labels[measure]} par {dim}",
        "visual": {"type": "chart", "display": display, "chartType": chart_type, "presentation": {}},
        "gridConfig": {"datasource": "pnl", "measures": [measure], "groupBy": [dim], "filters": {}, "asOf": None},
    }


def stress(n: int = 200) -> dict:
    """Many widgets, to check the page stays smooth: each one only loads its data when it scrolls into view."""
    combos = itertools.cycle(
        itertools.product(
            ["pnl_daily", "pnl_mtd", "pnl_ytd"],
            ["desk", "book", "business_line"],
            [("column", "chart"), ("bar", "chart"), ("column", "grid")],
        )
    )
    widgets = [_widget(i, m, d, *view) for i, (m, d, view) in zip(range(1, n + 1), combos, strict=False)]
    return {"id": "stress", "kind": "cockpit", "title": f"Cockpit stress · {n} widgets", "widgets": widgets}


def _add(page: dict, name: str, widgets: list[dict], order: list[str]) -> int:
    saved = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    version = len(page["versions"]) + 1
    page["versions"].append({"version": version, "name": name, "savedAt": saved, "widgets": widgets, "order": order})
    return version


def load() -> None:
    LAYOUTS.clear()
    seeds = [json.loads(p.read_text(encoding="utf-8")) for p in (SEED / "layouts").glob("*.json")]
    seeds.sort(key=lambda s: (s["kind"] != "vue", s["id"]))  # the Vue first, then the cockpits
    for seed in [*seeds, stress()]:
        page = {"id": seed["id"], "kind": seed["kind"], "title": seed["title"], "versions": []}
        _add(page, "initiale", seed["widgets"], [w["id"] for w in seed["widgets"]])
        LAYOUTS[page["id"]] = page


def summary(page: dict) -> dict:
    """The page and its versions, without their widgets."""
    versions = [{k: v[k] for k in ("version", "name", "savedAt")} for v in page["versions"]]
    return {"id": page["id"], "kind": page["kind"], "title": page["title"], "versions": versions}


def version(layout_id: str, number: int) -> dict:
    page = LAYOUTS.get(layout_id)
    if page is None or not 1 <= number <= len(page["versions"]):
        raise KeyError(f"version inconnue : {layout_id} v{number}")
    v = page["versions"][number - 1]
    return {"version": number, "name": v["name"], "widgets": v["widgets"], "order": v["order"]}


def save(layout_id: str, name: str, widgets: list[dict], order: list[str]) -> int:
    if layout_id not in LAYOUTS:
        raise KeyError(f"page inconnue : {layout_id}")
    if sorted(order) != sorted(w["id"] for w in widgets):
        raise ValueError("order doit lister exactement les widgets")
    return _add(LAYOUTS[layout_id], name, widgets, order)


def library() -> list[dict]:
    entries = json.loads((SEED / "library.json").read_text(encoding="utf-8"))
    return [{"ref": e["ref"], "title": e["config"]["title"], "config": e["config"]} for e in entries]
