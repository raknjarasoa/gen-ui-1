"""The fixture is small enough to check by hand: see data/fixture/README.md."""

import shutil
from concurrent.futures import ThreadPoolExecutor

import pytest
from app_api.pnl import PnlStore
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
    assert r["missing"] == [{"date": "2026-11-27", "book": "EQ-PAR-03", "trader": "Erin", "instrument": "GAMMA"}]


def test_earlier_missing_close_keeps_the_mtd_partial(tmp_path):
    """GAMMA has no close on 27/11 but has one again on 30/11: the 30/11 MTD still lacks the 27/11 line."""
    shutil.copytree(REPO_ROOT / "data" / "fixture", tmp_path, dirs_exist_ok=True)
    with open(tmp_path / "market_eod.csv", "a") as f:
        f.writelines(f"2026-11-30,{i},{c},0,1,0,0,0\n" for i, c in [("ACME", 52), ("BETA", 29), ("GAMMA", 101)])
    r = PnlStore(tmp_path).compute_pnl(["pnl_daily", "pnl_mtd"], ["trader"], {"trader": ["Erin"]})
    assert r["as_of"] == "2026-11-30"
    assert [m["date"] for m in r["missing"]] == ["2026-11-27", "2026-11-30"]  # 30/11 lacks the 27/11 close
    daily = PnlStore(tmp_path).compute_pnl(["pnl_daily"], ["trader"], {"trader": ["Erin"]})
    assert [m["date"] for m in daily["missing"]] == ["2026-11-30"]


def test_totals_are_the_sum_of_the_displayed_rows():
    """Rounding grain = the returned row: on 24/06/2026 the raw sum and the rounded rows differ by 1 cent."""
    demo = PnlStore(REPO_ROOT / "data" / "demo")
    r = demo.compute_pnl(["pnl_daily"], ["desk", "book", "trader"], as_of="2026-06-24")
    assert r["totals"]["pnl_daily"] == round(sum(x["pnl_daily"] for x in r["rows"]), 2) == -392857.49


def test_concurrent_calls_do_not_share_a_cursor(store):
    def run(i):
        if i % 2:
            return store.compute_pnl(["pnl_daily"], ["book"], {"book": ["EQ-PAR-01"]})["totals"]
        return store.pnl_explain("EQ-PAR-02")["total"]

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(run, range(200)))
    assert results == [{"pnl_daily": 210} if i % 2 else -25 for i in range(200)]


def test_explain_adds_up(store):
    e = store.pnl_explain("EQ-PAR-01")
    f = {x["factor"]: x["pnl"] for x in e["factors"]}
    assert e["total"] == 210
    assert f["delta"] == 200 and f["new_trades"] == 10 and f["unexplained"] == 0


def test_explain_exact_lines_not_the_whole_book(store):
    alice = store.pnl_explain(lines=[{"book": "EQ-PAR-01", "trader": "Alice"}])
    assert alice["total"] == 130 and alice["book"] == "EQ-PAR-01 / Alice"
    across = store.pnl_explain(lines=[{"book": "EQ-PAR-01", "trader": "Bob"}, {"book": "EQ-PAR-02", "trader": "Dave"}])
    assert across["total"] == 35  # 80 - 45: only the two selected lines


def test_explain_reports_missing_lines(store):
    assert store.pnl_explain("EQ-PAR-03")["missing_lines"] == 1


def test_unknown_dimension_is_rejected(store):
    with pytest.raises(ValueError):
        store.compute_pnl(["pnl_daily"], ["desk; DROP TABLE books"])
