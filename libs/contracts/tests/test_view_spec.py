import json

import pytest
from contracts.view_spec import ViewSpec, apply_patch
from py_common.config import REPO_ROOT
from pydantic import ValidationError

CATALOG = REPO_ROOT / "libs" / "contracts"


def test_shared_example_is_valid():
    ViewSpec.model_validate_json((CATALOG / "view-spec.example.json").read_text())


def test_exported_schema_is_up_to_date():
    exported = json.loads((CATALOG / "view-spec.schema.json").read_text())
    assert exported == ViewSpec.model_json_schema(), "run: uv run python libs/contracts/export_schema.py"


def test_chart_defaults_to_first_group_and_measure():
    v = ViewSpec(measures=["pnl_daily"], groupBy=["desk"])
    assert v.chart and (v.chart.x, v.chart.y) == ("desk", "pnl_daily")


def test_duplicate_measure_is_rejected():
    with pytest.raises(ValidationError):
        ViewSpec(measures=["pnl_daily", "pnl_daily"])


def test_patch_group_by_trader_and_add_mtd():
    v = ViewSpec(measures=["pnl_daily"], groupBy=["desk"])
    p = apply_patch(
        v,
        [
            {"op": "replace", "path": "/groupBy", "value": ["trader"]},
            {"op": "add", "path": "/measures/-", "value": "pnl_mtd"},
        ],
    )
    assert p.groupBy == ["trader"] and p.measures == ["pnl_daily", "pnl_mtd"]
    assert p.chart and p.chart.x == "trader"  # derived chart follows the new grouping


def test_patch_that_duplicates_a_measure_is_rejected():
    v = ViewSpec(measures=["pnl_daily", "pnl_mtd"])
    with pytest.raises(ValueError):
        apply_patch(v, [{"op": "add", "path": "/measures/-", "value": "pnl_mtd"}])


def test_unknown_field_is_rejected():
    with pytest.raises(ValueError):
        apply_patch(ViewSpec(measures=["pnl_daily"]), [{"op": "add", "path": "/colour", "value": "red"}])


def test_removing_the_last_measure_is_a_validation_error_not_a_crash():
    with pytest.raises(ValueError):
        apply_patch(ViewSpec(measures=["pnl_daily"]), [{"op": "remove", "path": "/measures/0"}])


def test_removing_group_by_falls_back_to_its_default():
    v = ViewSpec(measures=["pnl_daily"], groupBy=["trader"])
    p = apply_patch(v, [{"op": "remove", "path": "/groupBy"}])
    assert p.groupBy == ["desk"] and p.chart and p.chart.x == "desk"
