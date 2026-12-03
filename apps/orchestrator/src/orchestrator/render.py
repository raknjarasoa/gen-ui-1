"""ViewSpec + data -> A2UI v0.9 messages. Pure functions: easy to read and to test.

Rules (see docs/architecture.md):
  * component ids are stable ("kpi", "chart", "grid"): an update replaces, never duplicates;
  * view, rows and totals always travel together in ONE updateDataModel at the root,
    so the KPI can never show the previous perimeter;
  * components bind to the data model with {"path": ...}: rows are never copied into component props.
"""

import datetime as dt

from contracts.view_spec import CATALOG_ID, ViewSpec

VERSION = "v0.9.1"
MAIN, EXPLAIN = "main", "explain"


def fr_date(iso: str) -> str:
    return dt.date.fromisoformat(iso).strftime("%d/%m/%Y")


def _msg(kind: str, **body) -> dict:
    return {"version": VERSION, kind: body}


def _bind(**paths: str) -> dict:
    return {name: {"path": path} for name, path in paths.items()}


def drawable(view: ViewSpec, rows: list[dict]) -> ViewSpec:
    """A pie cannot show a loss: with a negative slice the view is drawn (and reported to the LLM) as columns."""
    chart = view.chart
    if not chart or chart.type != "pie":
        return view
    sums: dict = {}
    for row in rows:
        sums[row.get(chart.x)] = sums.get(row.get(chart.x), 0) + (row.get(chart.y) or 0)
    if all(v >= 0 for v in sums.values()):
        return view
    return view.model_copy(update={"chart": chart.model_copy(update={"type": "column"})})


def view_components(view: ViewSpec) -> list[dict]:
    common = _bind(view="/view", rows="/rows", meta="/meta")
    catalog = {
        "kpi": {
            "id": "kpi",
            "component": "Kpi",
            **_bind(view="/view", totals="/totals", meta="/meta", missing="/missing"),
        },
        "chart": {"id": "chart", "component": "PnlChart", **common},
        "grid": {"id": "grid", "component": "PnlGrid", **common},
    }
    return [
        {"id": "root", "component": "Column", "children": ["title", *view.views]},
        {"id": "title", "component": "Text", "variant": "h3", **_bind(text="/title")},
        *(catalog[v] for v in view.views),
    ]


def main_surface(view: ViewSpec, data: dict, *, created: bool, views_changed: bool) -> list[dict]:
    messages = []
    if not created:
        messages.append(_msg("createSurface", surfaceId=MAIN, catalogId=CATALOG_ID))
    if not created or views_changed:
        messages.append(_msg("updateComponents", surfaceId=MAIN, components=view_components(view)))
    messages.append(
        _msg(
            "updateDataModel",
            surfaceId=MAIN,
            path="/",
            value={
                "title": f"{view.title()} · {fr_date(data['as_of'])}",
                "view": view.model_dump(mode="json", exclude_none=True),
                "rows": data["rows"],
                "totals": data["totals"],
                "meta": data["meta"],
                "missing": data["missing"],
            },
        )
    )
    return messages


def explain_surface(explain: dict, *, created: bool) -> list[dict]:
    messages = []
    if not created:
        messages += [
            _msg("createSurface", surfaceId=EXPLAIN, catalogId=CATALOG_ID),
            _msg(
                "updateComponents",
                surfaceId=EXPLAIN,
                components=[
                    {"id": "root", "component": "Column", "children": ["title", "waterfall"]},
                    {"id": "title", "component": "Text", "variant": "h3", **_bind(text="/title")},
                    {"id": "waterfall", "component": "Waterfall", **_bind(factors="/factors", total="/total")},
                ],
            ),
        ]
    missing = explain.get("missing_lines") or 0
    partial = f" · partiel : {missing} ligne(s) sans cours exclue(s)" if missing else ""
    messages.append(
        _msg(
            "updateDataModel",
            surfaceId=EXPLAIN,
            path="/",
            value={
                "title": f"PnL explain · {explain['book']} · {fr_date(explain['as_of'])}{partial}",
                "factors": explain["factors"],
                "total": explain["total"],
            },
        )
    )
    return messages
