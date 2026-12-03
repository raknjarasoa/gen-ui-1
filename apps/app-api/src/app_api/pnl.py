"""PnL computed in SQL by DuckDB from four CSV files. No LLM here: this is the source of truth.

Daily PnL of a (book, trader, instrument) line on séance J, with P = previous séance:
    position(P) x multiplier x (close J - close P)       # what we held overnight
  + sum of trades on J: qty x multiplier x (close J - trade price)
A missing close makes the line NULL and it is reported in `missing` (with its date), never silently interpolated.
Rounding grain: the returned row. Totals are the sum of the rounded rows, so KPI, grid and chart always agree.
Each query runs on its own cursor: the MCP server calls these tools from worker threads.
"""

from datetime import date
from pathlib import Path

import duckdb

DIMENSIONS = {
    "business_line": "Métier",
    "desk": "Desk",
    "book": "Book",
    "trader": "Trader",
    "instrument": "Instrument",
}
MEASURES = {"pnl_daily": "PnL jour", "pnl_mtd": "PnL MTD", "pnl_ytd": "PnL YTD"}

_VIEWS = """
CREATE TABLE seances AS SELECT DISTINCT date FROM market ORDER BY date;
CREATE VIEW calendar AS SELECT date, LAG(date) OVER (ORDER BY date) AS prev_date FROM seances;
CREATE VIEW trades_day AS
  SELECT date, book, trader, instrument, SUM(qty) AS qty, SUM(qty * price) AS notional
  FROM trades GROUP BY ALL;
CREATE VIEW lines AS
  SELECT c.date, c.prev_date, p.book, p.trader, p.instrument
  FROM calendar c JOIN positions p ON p.date = c.prev_date
  UNION
  SELECT c.date, c.prev_date, t.book, t.trader, t.instrument
  FROM calendar c JOIN trades_day t ON t.date = c.date;
CREATE VIEW pnl_lines AS
  SELECT l.date, l.prev_date, l.book, l.trader, l.instrument, b.desk, b.business_line,
         i.kind, i.underlying, i.multiplier,
         COALESCE(p.qty, 0) AS prev_qty, t.qty AS trade_qty, t.notional AS trade_notional,
         m1.close AS close, m0.close AS prev_close, m1.vol AS vol, m0.vol AS prev_vol,
         m0.delta, m0.gamma, m0.vega, m0.theta,
         u1.close AS und_close, u0.close AS und_prev_close,
         CASE WHEN m1.close IS NULL OR (COALESCE(p.qty, 0) <> 0 AND m0.close IS NULL) THEN NULL
              ELSE COALESCE(p.qty, 0) * i.multiplier * (m1.close - COALESCE(m0.close, 0))
                   + COALESCE(i.multiplier * (t.qty * m1.close - t.notional), 0)
         END AS pnl,
         COALESCE(i.multiplier * (t.qty * m1.close - t.notional), 0) AS trade_pnl
  FROM lines l
  JOIN books b USING (book)
  JOIN instruments i USING (instrument)
  LEFT JOIN positions p ON p.date = l.prev_date AND p.book = l.book
                        AND p.trader = l.trader AND p.instrument = l.instrument
  LEFT JOIN trades_day t ON t.date = l.date AND t.book = l.book
                         AND t.trader = l.trader AND t.instrument = l.instrument
  LEFT JOIN market m1 ON m1.date = l.date AND m1.instrument = l.instrument
  LEFT JOIN market m0 ON m0.date = l.prev_date AND m0.instrument = l.instrument
  LEFT JOIN market u1 ON u1.date = l.date AND u1.instrument = i.underlying
  LEFT JOIN market u0 ON u0.date = l.prev_date AND u0.instrument = i.underlying;
"""


class PnlStore:
    def __init__(self, folder: Path):
        self.db = duckdb.connect()
        for table, file in [
            ("books", "books.csv"),
            ("instruments", "instruments.csv"),
            ("market", "market_eod.csv"),
            ("positions", "positions_eod.csv"),
            ("trades", "trades.csv"),
        ]:
            self.db.execute(f"CREATE TABLE {table} AS SELECT * FROM read_csv_auto(?)", [str(folder / file)])
        self.db.execute(_VIEWS)

    # ---- metadata -------------------------------------------------------------------------
    def semantic_layer(self) -> dict:
        first, last = self._sql("SELECT MIN(date), MAX(date) FROM seances").fetchone()
        values = {
            dim: [r[0] for r in self._sql(f"SELECT DISTINCT {dim} FROM pnl_lines ORDER BY 1").fetchall()]
            for dim in ("business_line", "desk", "book")
        }
        return {
            "currency": "EUR",
            "first_seance": first.isoformat(),
            "last_seance": last.isoformat(),
            "dimensions": [{"name": k, "label": v} for k, v in DIMENSIONS.items()],
            "measures": [{"name": k, "label": v, "unit": "EUR"} for k, v in MEASURES.items()],
            "values": values,
        }

    def _as_of(self, as_of: str | None) -> date:
        """Latest séance on or before `as_of` (default: last séance of the dataset)."""
        row = self._sql(
            "SELECT MAX(date) FROM seances WHERE ? IS NULL OR date <= CAST(? AS DATE)", [as_of, as_of]
        ).fetchone()
        if row[0] is None:
            raise ValueError(f"Aucune séance au plus tard le {as_of}")
        return row[0]

    @staticmethod
    def _where(filters: dict[str, list[str]]) -> tuple[str, list]:
        sql, params = [], []
        for dim, values in (filters or {}).items():
            if dim not in DIMENSIONS:
                raise ValueError(f"Filtre inconnu : {dim}")
            sql.append(f"list_contains(?, {dim})")
            params.append(list(values))
        return "".join(f" AND {s}" for s in sql), params

    # ---- compute ----------------------------------------------------------------------------
    def compute_pnl(
        self,
        measures: list[str],
        dimensions: list[str],
        filters: dict[str, list[str]] | None = None,
        as_of: str | None = None,
    ) -> dict:
        unknown = [m for m in measures if m not in MEASURES] + [d for d in dimensions if d not in DIMENSIONS]
        if unknown or not measures:
            raise ValueError(f"Mesures ou dimensions inconnues : {unknown or 'aucune mesure'}")
        day = self._as_of(as_of)
        month, year = day.replace(day=1), day.replace(month=1, day=1)
        # The dates come from the database itself (not from the caller), so inlining them is safe.
        windows = {
            "pnl_daily": f"date = DATE '{day}'",
            "pnl_mtd": f"date >= DATE '{month}'",
            "pnl_ytd": f"date >= DATE '{year}'",
        }
        select = ", ".join(f"ROUND(SUM(pnl) FILTER (WHERE {windows[m]}), 2) AS {m}" for m in measures)
        where, fparams = self._where(filters or {})
        base = f"FROM pnl_lines WHERE date BETWEEN DATE '{year}' AND DATE '{day}'{where}"
        dims = ", ".join(dimensions)

        rows = self._dicts(
            f"SELECT {dims + ', ' if dims else ''}{select} {base}"
            + (f" GROUP BY {dims} ORDER BY {dims}" if dims else ""),
            fparams,
        )
        totals = {}
        for m in measures:
            values = [r[m] for r in rows if r[m] is not None]
            totals[m] = round(sum(values), 2) if values else None
        # Every missing close inside the widest requested window: an earlier gap makes the MTD/YTD partial too.
        start = min({"pnl_daily": day, "pnl_mtd": month, "pnl_ytd": year}[m] for m in measures)
        missing = self._dicts(
            "SELECT CAST(date AS VARCHAR) AS date, book, trader, instrument FROM pnl_lines"
            f" WHERE date BETWEEN DATE '{start}' AND DATE '{day}' AND pnl IS NULL{where} ORDER BY ALL",
            fparams,
        )
        return {
            "as_of": day.isoformat(),
            "measures": measures,
            "dimensions": dimensions,
            "rows": rows,
            "totals": totals,
            "missing": missing,
            "meta": {
                "currency": "EUR",
                "labels": {**{k: v for k, v in DIMENSIONS.items()}, **MEASURES},
            },
        }

    def pnl_explain(self, book: str | None = None, as_of: str | None = None, lines: list[dict] | None = None) -> dict:
        """Split the daily PnL of one book, or of exact (book, trader) lines, into Greek factors taken at the
        previous close, plus new trades."""
        day = self._as_of(as_of)
        if lines:
            scope, param = "list_contains(?, [book, trader])", [[line["book"], line["trader"]] for line in lines]
            label = lines[0]["book"] + (f" / {lines[0]['trader']}" if len(lines) == 1 else f" + {len(lines) - 1}")
        elif book:
            scope, param, label = "book = ?", book, book
        else:
            raise ValueError("pnl_explain : préciser un book ou des lignes (book, trader)")
        q = """
        SELECT
          ROUND(SUM(pnl), 2) AS total,
          ROUND(SUM(prev_qty * multiplier * delta * (und_close - und_prev_close)), 2) AS delta,
          ROUND(SUM(prev_qty * multiplier * 0.5 * gamma * POW(und_close - und_prev_close, 2)), 2) AS gamma,
          ROUND(SUM(prev_qty * multiplier * vega * (vol - prev_vol)), 2) AS vega,
          ROUND(SUM(prev_qty * multiplier * theta * (date - prev_date)), 2) AS theta,
          ROUND(SUM(trade_pnl), 2) AS new_trades,
          COUNT(*) FILTER (WHERE pnl IS NULL) AS missing
        FROM pnl_lines WHERE date = ? AND {scope}
        """
        r = self._dicts(q.format(scope=scope), [day, param])[0]
        if r["total"] is None and not r["missing"]:
            raise ValueError(f"Book ou lignes inconnus, ou sans position : {label}")
        labels = {"delta": "Delta", "gamma": "Gamma", "vega": "Vega", "theta": "Theta"}
        factors = [{"factor": k, "label": v, "pnl": r[k] or 0.0} for k, v in labels.items()]
        factors.append({"factor": "new_trades", "label": "Nouveaux trades", "pnl": r["new_trades"] or 0.0})
        explained = sum(f["pnl"] for f in factors)
        factors.append({"factor": "unexplained", "label": "Inexpliqué", "pnl": round((r["total"] or 0) - explained, 2)})
        top = self._dicts(
            f"SELECT instrument, ROUND(SUM(pnl), 2) AS pnl FROM pnl_lines WHERE date = ? AND {scope}"
            " GROUP BY instrument ORDER BY ABS(SUM(pnl)) DESC NULLS LAST LIMIT 3",
            [day, param],
        )
        return {
            "book": label,
            "lines": len(lines) if lines else None,
            "as_of": day.isoformat(),
            "total": r["total"],
            "factors": factors,
            "top_instruments": top,
            "missing_lines": r["missing"],
            "currency": "EUR",
        }

    def _sql(self, sql: str, params: list | None = None) -> duckdb.DuckDBPyConnection:
        """One cursor per query: a shared connection would let concurrent tool calls read each other's results."""
        return self.db.cursor().execute(sql, params)

    def _dicts(self, sql: str, params: list) -> list[dict]:
        cur = self._sql(sql, params)
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, row, strict=True)) for row in cur.fetchall()]
