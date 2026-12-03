"""What the agent may write in a widget: the wizard input (WizardModel) and the settings without a screen
(Presentation). Validated here, before any STATE_DELTA leaves the orchestrator (agent_state.py).
TypeScript mirror: libs/web-widgets/src/contracts.ts. Allowed values = the semantic layer of app-api.
"""

import datetime as dt
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Dimension = Literal["business_line", "desk", "book", "trader", "instrument"]
Measure = Literal["pnl_daily", "pnl_mtd", "pnl_ytd"]
ChartType = Literal["column", "bar", "line", "pie"]
# Named formats, never code: the browser maps each name to a formatter function (web-widgets/src/format.ts).
Format = Literal["eur", "keur", "meur", "compact"]
# An unknown key is an error, not silently dropped: the LLM learns its mistake and corrects it.
STRICT = ConfigDict(extra="forbid")


class WizardModel(BaseModel):
    """The three wizard steps: type > source > customisation. The agent writes the same thing to create a widget."""

    model_config = STRICT
    type: Literal["chart", "table"] = Field(description="chart : bascule grille/graphique ; table : grille seule")
    datasource: Literal["pnl"] = "pnl"
    measures: list[Measure] = Field(min_length=1)
    groupBy: list[Dimension] = Field(min_length=1)
    filters: dict[Dimension, list[str]] = Field(default_factory=dict)
    asOf: dt.date | None = Field(default=None, description="Séance ; absent = dernière séance")
    chartType: ChartType | None = Field(default=None, description="Seulement si type = chart ; défaut column")
    title: str | None = Field(default=None, description="Défaut : dérivé des mesures et du regroupement")

    @field_validator("measures", "groupBy")
    @classmethod
    def _no_duplicates(cls, values: list) -> list:
        if len(values) != len(set(values)):
            raise ValueError(f"valeurs en double : {values}")
        return values

    @model_validator(mode="after")
    def _chart_type_only_for_charts(self) -> "WizardModel":
        if self.type == "table" and self.chartType:
            raise ValueError("chartType seulement si type = chart")
        return self


class TooltipLine(BaseModel):
    model_config = STRICT
    field: Dimension | Measure
    format: Format | None = None


class Tooltip(BaseModel):
    model_config = STRICT
    lines: list[TooltipLine] = Field(min_length=1)


class YAxis(BaseModel):
    model_config = STRICT
    title: str | None = None
    format: Format | None = None
    min: float | None = None
    max: float | None = None

    @model_validator(mode="after")
    def _min_below_max(self) -> "YAxis":
        if self.min is not None and self.max is not None and self.min >= self.max:
            raise ValueError(f"yAxis.min ({self.min}) doit être inférieur à yAxis.max ({self.max})")
        return self


class XAxis(BaseModel):
    model_config = STRICT
    title: str | None = None
    sort: Literal["name", "value_asc", "value_desc"] | None = None


class GridPresentation(BaseModel):
    model_config = STRICT
    format: Format | None = None
    pinned: list[Dimension] = Field(default_factory=list, description="Colonnes figées à gauche")


class Presentation(BaseModel):
    """Settings with no screen in the app: the chat is their only menu. Every field is optional:
    absent = today's default rendering."""

    model_config = STRICT
    tooltip: Tooltip | None = None
    yAxis: YAxis | None = None
    xAxis: XAxis | None = None
    legend: Literal["bottom", "right", "none"] | None = None
    dataLabels: bool | None = None
    grid: GridPresentation | None = None

    def fields(self) -> list[str]:
        """Every data field this presentation names: each must exist in the widget (see WidgetState)."""
        lines = self.tooltip.lines if self.tooltip else []
        return [line.field for line in lines] + (self.grid.pinned if self.grid else [])
