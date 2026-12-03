import pytest
from app_api import layouts
from app_api.main import app
from fastapi.testclient import TestClient


@pytest.fixture
def api():
    layouts.load()  # every test starts from the seeds
    return TestClient(app)


def test_pages_are_seeded_with_one_version(api):
    pages = {p["id"]: p for p in api.get("/api/layouts").json()}
    assert {"pnl-desk", "eqd", "stress"} <= pages.keys()
    assert pages["pnl-desk"]["kind"] == "vue" and pages["eqd"]["kind"] == "cockpit"
    assert [v["version"] for v in pages["eqd"]["versions"]] == [1]


def test_stress_has_200_widgets(api):
    stress = api.get("/api/layouts/stress/versions/1").json()
    assert len(stress["widgets"]) == 200 and len(set(stress["order"])) == 200


def test_save_then_go_back_to_an_older_version(api):
    v1 = api.get("/api/layouts/eqd/versions/1").json()
    kept = v1["widgets"][:2]
    saved = api.post("/api/layouts/eqd/versions", json={"name": "clôture", "widgets": kept, "order": ["w-2", "w-1"]})
    assert saved.json() == {"version": 2}
    assert [v["name"] for v in api.get("/api/layouts/eqd").json()["versions"]] == ["initiale", "clôture"]
    assert api.get("/api/layouts/eqd/versions/2").json()["order"] == ["w-2", "w-1"]
    assert api.get("/api/layouts/eqd/versions/1").json()["widgets"] == v1["widgets"]  # older version untouched


def test_bad_requests_are_refused(api):
    assert api.get("/api/layouts/nope").status_code == 404
    assert api.get("/api/layouts/eqd/versions/9").status_code == 404
    mismatch = {"name": "x", "widgets": [], "order": ["w-1"]}
    assert api.post("/api/layouts/eqd/versions", json=mismatch).status_code == 400
    unknown = api.post("/api/compute", json={"measures": ["var_1d"], "groupBy": ["desk"]})
    assert unknown.status_code == 400 and "var_1d" in unknown.json()["detail"]


def test_library_entries_are_widget_configs(api):
    entries = api.get("/api/library").json()
    assert all(e["title"] == e["config"]["title"] and "gridConfig" in e["config"] for e in entries)
    assert "pnl-ytd-desk" in {e["ref"] for e in entries}


def test_compute_returns_rows_at_the_book_trader_grain_and_totals_only_totals(api):
    config = {"measures": ["pnl_daily"], "groupBy": ["desk"]}
    rows = api.post("/api/compute", json=config).json()
    assert rows["dimensions"] == ["desk", "book", "trader"]
    totals = api.post("/api/totals", json=config).json()
    assert set(totals) == {"as_of", "totals", "missing"} and totals["totals"] == rows["totals"]
