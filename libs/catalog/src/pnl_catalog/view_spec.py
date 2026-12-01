"""The ViewSpec: the small intent the LLM writes. Code (never the LLM) turns it into AG Grid / Highcharts config.

Single source of truth for Python. `view-spec.schema.json` is exported from it and
`view-spec.example.json` is checked by both the Python and the Angular tests.
"""

import datetime as dt
from typing import Literal

import jsonpatch
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CATALOG_ID = "https://generative-ui.local/catalogs/pnl/v1"

Dimension = Literal["business_line", "desk", "book", "trader", "instrument"]
Measure = Literal["pnl_daily", "pnl_mtd", "pnl_ytd"]
View = Literal["kpi", "chart", "grid"]
DIMENSIONS: tuple[str, ...] = Dimension.__args__
MEASURES: tuple[str, ...] = Measure.__args__
VIEWS: tuple[str, ...] = View.__args__


def _unique(values: list) -> list:
    if len(values) != len(set(values)):
        raise ValueError(f"valeurs en double : {values}")
    return values


class ChartSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["column", "bar", "line", "pie"] = "column"
    x: Dimension = Field(description="Dimension en abscisse, doit faire partie de groupBy")
    y: Measure = Field(description="Mesure affichée, doit faire partie de measures")


class ViewSpec(BaseModel):
    """What to show. Example: daily PnL by desk, as KPI + chart + grid."""

    model_config = ConfigDict(extra="forbid")
    views: list[View] = Field(default=["kpi", "chart", "grid"], min_length=1)
    measures: list[Measure] = Field(min_length=1)
    groupBy: list[Dimension] = Field(default=["desk"], min_length=1)
    filters: dict[Dimension, list[str]] = Field(default_factory=dict)
    asOf: dt.date | None = Field(default=None, description="Séance, par défaut la dernière disponible")
    chart: ChartSpec | None = None

    @field_validator("views", "measures", "groupBy")
    @classmethod
    def _no_duplicates(cls, values: list) -> list:
        return _unique(values)

    @model_validator(mode="after")
    def _chart_is_consistent(self) -> "ViewSpec":
        if "chart" in self.views and self.chart is None:
            self.chart = ChartSpec(x=self.groupBy[0], y=self.measures[0])
        if self.chart:
            if self.chart.x not in self.groupBy:
                raise ValueError(f"chart.x={self.chart.x} doit faire partie de groupBy={self.groupBy}")
            if self.chart.y not in self.measures:
                raise ValueError(f"chart.y={self.chart.y} doit faire partie de measures={self.measures}")
        return self

    def data_dimensions(self) -> list[str]:
        """Rows are fetched at the trader grain so AG Grid can group them itself (Enterprise row grouping)."""
        return list(dict.fromkeys([*self.groupBy, "book", "trader"]))

    def title(self) -> str:
        labels = {"pnl_daily": "PnL jour", "pnl_mtd": "PnL MTD", "pnl_ytd": "PnL YTD"}
        dims = {
            "business_line": "métier",
            "desk": "desk",
            "book": "book",
            "trader": "trader",
            "instrument": "instrument",
        }
        flt = " · ".join(f"{', '.join(v)}" for v in self.filters.values())
        text = f"{' / '.join(labels[m] for m in self.measures)} par {' > '.join(dims[d] for d in self.groupBy)}"
        return f"{text}{f' · {flt}' if flt else ''}"


def apply_patch(view: ViewSpec, ops: list[dict]) -> ViewSpec:
    """Apply an RFC 6902 JSON Patch to a ViewSpec and validate the WHOLE result (raises ValueError)."""
    try:
        patched = jsonpatch.apply_patch(view.model_dump(mode="json", exclude_none=True), ops)
    except (jsonpatch.JsonPatchException, jsonpatch.JsonPointerException, TypeError) as exc:
        raise ValueError(f"patch invalide : {exc}") from exc
    chart = patched.get("chart") if isinstance(patched, dict) else None
    if isinstance(chart, dict) and not any(str(op.get("path", "")).startswith("/chart") for op in ops):
        # The chart follows the new grouping/measures unless the patch changed it explicitly.
        # A removed groupBy falls back to its default; an empty list is left to the validation below.
        groups = patched.get("groupBy", ViewSpec.model_fields["groupBy"].default)
        measures = patched.get("measures") or []
        if groups and chart.get("x") not in groups:
            chart["x"] = groups[0]
        if measures and chart.get("y") not in measures:
            chart["y"] = measures[0]
    return ViewSpec.model_validate(patched)
