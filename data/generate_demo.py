"""Generate data/demo/*.csv: one year of synthetic EUR equity books, deterministic (fixed seed).

Run:  uv run python data/generate_demo.py
Planted story for the demo: on the last séance, CYMA drops 5% and its volatility jumps, and book
EQD-PAR-03 (short CYMA calls) loses about 2 M EUR, mostly through vega and gamma.
Options are priced with Black-Scholes (rate 0) so the Greeks are consistent with the prices.
"""

import csv
import math
import random
from datetime import date, timedelta
from pathlib import Path

OUT = Path(__file__).parent / "demo"
rng = random.Random(42)

DAYS = [d for d in (date(2026, 1, 2) + timedelta(n) for n in range(330)) if d.weekday() < 5]
DAYS = [d for d in DAYS if d <= date(2026, 11, 27)]
EXPIRY = date(2027, 6, 18)
EQUITIES = {
    "ALTA": 120,
    "BORE": 45,
    "CYMA": 80,
    "DELO": 210,
    "EVRA": 33,
    "FINO": 95,
    "GRAV": 150,
    "HELI": 60,
    "IRIS": 72,
    "JUNO": 18,
    "KORA": 260,
    "LUMA": 41,
}
OPTIONS = {"CYMA-C85": ("CYMA", 85), "ALTA-C130": ("ALTA", 130), "DELO-C220": ("DELO", 220), "GRAV-C160": ("GRAV", 160)}
BOOKS = {  # book: (desk, business line, traders, instruments)
    "EQC-PAR-01": ("Equity Cash", "Cash Equities", ["Alice", "Bob"], ["ALTA", "BORE", "EVRA"]),
    "EQC-PAR-02": ("Equity Cash", "Cash Equities", ["Chloé", "David"], ["FINO", "GRAV", "HELI"]),
    "EQC-PAR-03": ("Equity Cash", "Cash Equities", ["Emma", "Félix"], ["IRIS", "JUNO", "KORA"]),
    "EQC-PAR-04": ("Equity Cash", "Cash Equities", ["Gabriel", "Hugo"], ["LUMA", "ALTA", "CYMA"]),
    "D1-LDN-01": ("Delta One", "Cash Equities", ["Inès", "Jules"], ["DELO", "BORE"]),
    "D1-LDN-02": ("Delta One", "Cash Equities", ["Karim", "Léa"], ["KORA", "EVRA"]),
    "D1-LDN-03": ("Delta One", "Cash Equities", ["Manon", "Nathan"], ["GRAV", "LUMA"]),
    "D1-LDN-04": ("Delta One", "Cash Equities", ["Océane", "Paul"], ["FINO", "IRIS"]),
    "EQD-PAR-01": ("Equity Derivatives", "Derivatives", ["Quentin", "Rose"], ["ALTA-C130", "ALTA"]),
    "EQD-PAR-02": ("Equity Derivatives", "Derivatives", ["Sacha", "Théo"], ["DELO-C220", "DELO"]),
    "EQD-PAR-03": ("Equity Derivatives", "Derivatives", ["Ugo", "Victor"], ["CYMA-C85", "CYMA"]),
    "EQD-PAR-04": ("Equity Derivatives", "Derivatives", ["Wassim", "Yasmine"], ["GRAV-C160", "GRAV"]),
}


def ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def npdf(x):
    return math.exp(-x * x / 2) / math.sqrt(2 * math.pi)


def bs_call(s, k, vol_pts, day):
    """Price and Greeks per unit. vega per vol point, theta per calendar day."""
    t = (EXPIRY - day).days / 365
    sigma = vol_pts / 100
    d1 = (math.log(s / k) + 0.5 * sigma**2 * t) / (sigma * math.sqrt(t))
    d2 = d1 - sigma * math.sqrt(t)
    return {
        "close": s * ncdf(d1) - k * ncdf(d2),
        "delta": ncdf(d1),
        "gamma": npdf(d1) / (s * sigma * math.sqrt(t)),
        "vega": s * npdf(d1) * math.sqrt(t) / 100,
        "theta": -s * npdf(d1) * sigma / (2 * math.sqrt(t)) / 365,
    }


def main():
    OUT.mkdir(exist_ok=True)
    spot = dict(EQUITIES)
    vol = {u: rng.uniform(18, 32) for u in EQUITIES}
    market = []
    for i, day in enumerate(DAYS):
        if i:
            for u in spot:
                spot[u] *= math.exp(vol[u] / 100 / math.sqrt(252) * rng.gauss(0, 1))
                vol[u] = min(60, max(12, vol[u] + rng.gauss(0, 0.4)))
        if day == DAYS[-1]:  # the planted event
            spot["CYMA"] *= 0.95
            vol["CYMA"] += 8
        for u in EQUITIES:
            market.append(
                {
                    "date": day,
                    "instrument": u,
                    "close": round(spot[u], 4),
                    "vol": round(vol[u], 3),
                    "delta": 1,
                    "gamma": 0,
                    "vega": 0,
                    "theta": 0,
                }
            )
        for o, (u, k) in OPTIONS.items():
            g = bs_call(spot[u], k, vol[u], day)
            market.append(
                {
                    "date": day,
                    "instrument": o,
                    "close": round(g["close"], 4),
                    "vol": round(vol[u], 3),
                    **{x: round(g[x], 6) for x in ("delta", "gamma", "vega", "theta")},
                }
            )
    close = {(m["date"], m["instrument"]): m["close"] for m in market}

    # Positions: equities in shares, options in contracts of 100. EQD books are short calls, delta hedged.
    pos = {}
    for book, (_, _, traders, instruments) in BOOKS.items():
        for trader in traders:
            for inst in instruments:
                if inst in OPTIONS:
                    pos[(book, trader, inst)] = -rng.randint(300, 600)
                else:
                    pos[(book, trader, inst)] = rng.choice([-1, 1]) * rng.randint(2, 40) * 100
    # Size EQD-PAR-03 so the planted move costs about 2 M EUR.
    d0, d1 = DAYS[-2], DAYS[-1]
    m0 = next(m for m in market if m["date"] == d0 and m["instrument"] == "CYMA-C85")
    opt_move = close[(d1, "CYMA-C85")] - close[(d0, "CYMA-C85")]
    hedge_move = close[(d1, "CYMA")] - close[(d0, "CYMA")]
    per_contract = -100 * opt_move + 100 * m0["delta"] * hedge_move  # short 1 call, delta hedged
    contracts = round(2_000_000 / abs(per_contract) / 2)
    for trader in ("Ugo", "Victor"):
        pos[("EQD-PAR-03", trader, "CYMA-C85")] = -contracts
        pos[("EQD-PAR-03", trader, "CYMA")] = round(contracts * 100 * m0["delta"])

    positions, trades = [], []
    for i, day in enumerate(DAYS):
        if i and day != DAYS[-1]:
            for key in rng.sample(sorted(pos), 6):
                book, trader, inst = key
                if inst in OPTIONS or book == "EQD-PAR-03":
                    continue
                qty = rng.choice([-1, 1]) * rng.randint(1, 10) * 100
                price = round(close[(day, inst)] * (1 + rng.gauss(0, 0.004)), 4)
                trades.append(
                    {"date": day, "book": book, "trader": trader, "instrument": inst, "qty": qty, "price": price}
                )
                pos[key] += qty
        positions += [
            {"date": day, "book": b, "trader": t, "instrument": n, "qty": q}
            for (b, t, n), q in sorted(pos.items())
            if q
        ]

    def write(name, rows, fields):
        with open(OUT / name, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fields)
            w.writeheader()
            w.writerows(rows)

    write(
        "books.csv",
        [{"book": b, "desk": d, "business_line": bl, "currency": "EUR"} for b, (d, bl, _, _) in BOOKS.items()],
        ["book", "desk", "business_line", "currency"],
    )
    write(
        "instruments.csv",
        [{"instrument": u, "kind": "equity", "underlying": u, "multiplier": 1} for u in EQUITIES]
        + [{"instrument": o, "kind": "option", "underlying": u, "multiplier": 100} for o, (u, _) in OPTIONS.items()],
        ["instrument", "kind", "underlying", "multiplier"],
    )
    write("market_eod.csv", market, ["date", "instrument", "close", "vol", "delta", "gamma", "vega", "theta"])
    write("positions_eod.csv", positions, ["date", "book", "trader", "instrument", "qty"])
    write("trades.csv", trades, ["date", "book", "trader", "instrument", "qty", "price"])
    print(f"{len(DAYS)} séances, {len(positions)} positions, {len(trades)} trades -> {OUT}")


if __name__ == "__main__":
    main()
