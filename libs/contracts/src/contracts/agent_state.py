"""What the agent sees: AgentState, the projection of the browser's LayoutStore sent with every AG-UI message
(RunAgentInput.state). The orchestrator patches a copy of it and sends the changes back as STATE_DELTA.
TypeScript mirror: libs/web-widgets/src/contracts.ts (projected by apps/web/src/app/agent.service.ts).
"""

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from contracts.widget import STRICT, Presentation, WizardModel


class WidgetState(BaseModel):
    """One widget. rev grows only on manual edits: the agent's delta starts with `test rev`, so the user wins."""

    model_config = STRICT
    rev: int
    display: Literal["chart", "grid"]
    wizard: WizardModel
    presentation: Presentation = Field(default_factory=Presentation)

    @model_validator(mode="after")
    def _consistent(self) -> "WidgetState":
        if self.display == "chart" and self.wizard.type == "table":
            raise ValueError("un widget de type table ne s'affiche qu'en grille")
        # A filtered dimension stays known: a drill turns the grouping dimension into a filter.
        known = {*self.wizard.groupBy, *self.wizard.measures, *self.wizard.filters}
        unknown = [f for f in self.presentation.fields() if f not in known]
        if unknown:
            raise ValueError(f"presentation cite {unknown}, absents de groupBy, measures et filters")
        return self


class Page(BaseModel):
    model_config = STRICT
    kind: Literal["vue", "cockpit"]
    id: str
    version: int | None = Field(default=None, description="Version de layout chargée ; absent = jamais enregistré")
    dirty: bool = Field(default=False, description="Des changements non enregistrés")


class Line(BaseModel):
    """A selected grid line. Read by code (explain_selection), never shown to the LLM."""

    model_config = STRICT
    book: str
    trader: str


class Factor(BaseModel):
    model_config = STRICT
    factor: str
    label: str
    pnl: float


class Explain(BaseModel):
    """Written by the agent's code (aggregated factors only), drawn as a waterfall by the browser."""

    model_config = STRICT
    title: str
    total: float | None
    factors: list[Factor]


class AgentState(BaseModel):
    model_config = STRICT
    page: Page
    widgets: dict[str, WidgetState] = Field(default_factory=dict)
    order: list[str] = Field(default_factory=list)
    selection: list[Line] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list, description="Widgets modifiés à la main pendant le run")
    explain: Explain | None = None

    @model_validator(mode="after")
    def _order_lists_every_widget(self) -> "AgentState":
        if sorted(self.order) != sorted(self.widgets):
            raise ValueError(f"order {self.order} doit lister exactement les widgets {sorted(self.widgets)}")
        return self
