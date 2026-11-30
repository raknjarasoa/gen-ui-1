"""The fixture is small enough to check by hand: see data/fixture/README.md."""

import pytest
from mcp_pnl.pnl import PnlStore
from py_common.config import REPO_ROOT


@pytest.fixture(scope="module")
def store():
    return PnlStore(REPO_ROOT / "data" / "fixture")


def by(rows, key):
    return {r[key]: r for r in rows}


def test_pnl_by_trader_is_attributed(store):
    r = store.compute_pnl(["pnl_daily"], ["book", "trader"], {"book": ["EQ-PAR-01", "EQ-PAR-02"]})
    pnl = {(x["book"], x["trader"]): x["pnl_daily"] for x in r["rows"]}
    assert pnl == {
        ("EQ-PAR-01", "Alice"): 130,  # 60 x 2 + 10 x (52 - 51)
        ("EQ-PAR-01", "Bob"): 80,
        ("EQ-PAR-02", "Carol"): 20,  # short -20 x (29 - 30)
        ("EQ-PAR-02", "Dave"): -45,  # 50 x -1 + sale -10 x (29 - 29.5)
    }
    assert r["as_of"] == "2026-11-27"


def test_book_total_is_210(store):
    r = store.compute_pnl(["pnl_daily"], ["book"], {"book": ["EQ-PAR-01"]})
    assert r["rows"] == [{"book": "EQ-PAR-01", "pnl_daily": 210}]
    assert r["totals"] == {"pnl_daily": 210}


def test_missing_close_is_reported_not_interpolated(store):
    r = store.compute_pnl(["pnl_daily", "pnl_mtd"], ["desk"])
    assert r["totals"]["pnl_daily"] == 195  # 210 - 25 + 10, Erin/GAMMA excluded
    assert r["totals"]["pnl_mtd"] == 195  # 26/11 is the first séance: no PnL that day
    assert r["missing"] == [{"book": "EQ-PAR-03", "trader": "Erin", "instrument": "GAMMA"}]


def test_explain_adds_up(store):
    e = store.pnl_explain("EQ-PAR-01")
    f = {x["factor"]: x["pnl"] for x in e["factors"]}
    assert e["total"] == 210
    assert f["delta"] == 200 and f["new_trades"] == 10 and f["unexplained"] == 0


def test_unknown_dimension_is_rejected(store):
    with pytest.raises(ValueError):
        store.compute_pnl(["pnl_daily"], ["desk; DROP TABLE books"])
