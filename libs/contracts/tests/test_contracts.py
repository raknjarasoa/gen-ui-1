import json

import pytest
from contracts.agent_state import AgentState, WidgetState
from contracts.widget import Presentation, WizardModel
from py_common.config import REPO_ROOT
from pydantic import ValidationError

CONTRACTS = REPO_ROOT / "libs" / "contracts"
EXAMPLE = json.loads((CONTRACTS / "agent-state.example.json").read_text())
WIZARD = {"type": "chart", "measures": ["pnl_daily"], "groupBy": ["desk"]}


def widget(**changes) -> dict:
    return {"rev": 1, "display": "chart", "wizard": WIZARD, "presentation": {}, **changes}


def test_shared_example_is_valid():
    AgentState.model_validate(EXAMPLE)


def test_exported_schema_is_up_to_date():
    exported = json.loads((CONTRACTS / "agent-state.schema.json").read_text())
    assert exported == AgentState.model_json_schema(), "run: uv run python libs/contracts/export_schema.py"


def test_wizard_defaults():
    w = WizardModel.model_validate(WIZARD)
    assert (w.datasource, w.filters, w.asOf, w.chartType, w.title) == ("pnl", {}, None, None, None)


@pytest.mark.parametrize(
    "change",
    [
        {"measures": []},  # at least one measure
        {"groupBy": []},  # at least one dimension
        {"measures": ["pnl_daily", "pnl_daily"]},  # no duplicate
        {"groupBy": ["desk", "desk"]},
        {"measures": ["var_1d"]},  # values come from the semantic layer
        {"groupBy": ["country"]},
        {"filters": {"country": ["FR"]}},
        {"datasource": "risk"},  # one datasource
        {"type": "table", "chartType": "column"},  # chartType only for charts
        {"colour": "red"},  # unknown key
    ],
)
def test_wizard_rejects(change):
    with pytest.raises(ValidationError):
        WizardModel.model_validate({**WIZARD, **change})


@pytest.mark.parametrize(
    "presentation",
    [
        {"tooltip": {"lines": []}},  # an empty tooltip is a mistake, not a setting
        {"tooltip": {"lines": [{"field": "desk", "format": "usd"}]}},  # named formats only
        {"yAxis": {"min": 10, "max": 0}},
        {"legend": "top"},
        {"grid": {"pinned": ["country"]}},
        {"tooltip": {"lines": [{"field": "desk", "formatter": "function () {}"}]}},  # never code
    ],
)
def test_presentation_rejects(presentation):
    with pytest.raises(ValidationError):
        Presentation.model_validate(presentation)


def test_a_table_is_only_shown_as_a_grid():
    with pytest.raises(ValidationError, match="table"):
        WidgetState.model_validate(widget(wizard={**WIZARD, "type": "table"}))
    WidgetState.model_validate(widget(display="grid", wizard={**WIZARD, "type": "table"}))


def test_presentation_only_names_fields_of_the_widget():
    tooltip = {"tooltip": {"lines": [{"field": "trader"}]}}
    with pytest.raises(ValidationError, match="trader"):
        WidgetState.model_validate(widget(presentation=tooltip))
    with pytest.raises(ValidationError, match="book"):
        WidgetState.model_validate(widget(presentation={"grid": {"pinned": ["book"]}}))
    WidgetState.model_validate(widget(presentation={"tooltip": {"lines": [{"field": "desk"}]}}))
    drilled = {**WIZARD, "groupBy": ["book"], "filters": {"desk": ["Equity Cash"]}}
    WidgetState.model_validate(widget(wizard=drilled, presentation={"tooltip": {"lines": [{"field": "desk"}]}}))


def test_order_lists_exactly_the_widgets():
    with pytest.raises(ValidationError, match="order"):
        AgentState.model_validate({**EXAMPLE, "order": ["w-3"]})
    with pytest.raises(ValidationError, match="order"):
        AgentState.model_validate({**EXAMPLE, "order": ["w-3", "w-12", "w-99"]})


def test_dump_omits_what_is_absent():
    """Absent = default rendering: the dump sent back to the browser carries no nulls."""
    state = AgentState.model_validate(EXAMPLE).model_dump(mode="json", exclude_none=True)
    assert state["widgets"]["w-3"]["wizard"] == EXAMPLE["widgets"]["w-3"]["wizard"]
    assert state["widgets"]["w-12"] == EXAMPLE["widgets"]["w-12"]
