import { describe, expect, it } from 'vitest';
import example from '../../contracts/view-spec.example.json';
import schema from '../../contracts/view-spec.schema.json';
import { aggregate, buildChartOptions, buildWaterfallOptions } from './build-chart-options';
import { buildGridOptions, groupLevels } from './build-grid-options';
import type { Dimension, Measure } from './contracts';
import type { ChartSpec, PnlMeta, PnlRow, View, ViewSpec } from './view-spec';

// Every key and enum value of the TypeScript mirror, listed exhaustively: `satisfies Record<...>` makes `tsc`
// (run by the test target) reject a missing or extra entry, and the test compares them with the Python schema.
const KEYS = { views: 1, measures: 1, groupBy: 1, filters: 1, asOf: 1, chart: 1 } satisfies Record<keyof ViewSpec, 1>;
const CHART_KEYS = { type: 1, x: 1, y: 1 } satisfies Record<keyof ChartSpec, 1>;
const VIEWS = { kpi: 1, chart: 1, grid: 1 } satisfies Record<View, 1>;
const MEASURES = { pnl_daily: 1, pnl_mtd: 1, pnl_ytd: 1 } satisfies Record<Measure, 1>;
const DIMENSIONS = { business_line: 1, desk: 1, book: 1, trader: 1, instrument: 1 } satisfies Record<Dimension, 1>;
const CHART_TYPES = { column: 1, bar: 1, line: 1, pie: 1 } satisfies Record<ChartSpec['type'], 1>;
const keys = (o: object) => Object.keys(o).sort();
const shared = example as ViewSpec;
const meta: PnlMeta = {
  currency: 'EUR',
  labels: { desk: 'Desk', book: 'Book', trader: 'Trader', pnl_daily: 'PnL jour' },
};
// The hand-checkable fixture (data/fixture/README.md), at the book x trader grain.
const rows: PnlRow[] = [
  { desk: 'Equity Cash', book: 'EQ-PAR-01', trader: 'Alice', pnl_daily: 130 },
  { desk: 'Equity Cash', book: 'EQ-PAR-01', trader: 'Bob', pnl_daily: 80 },
  { desk: 'Equity Cash', book: 'EQ-PAR-02', trader: 'Carol', pnl_daily: 20 },
  { desk: 'Equity Cash', book: 'EQ-PAR-02', trader: 'Dave', pnl_daily: -45 },
  { desk: 'Equity Cash', book: 'EQ-PAR-03', trader: 'Erin', pnl_daily: null },
];

describe('ViewSpec shared with Python', () => {
  it('has the same fields and values as the exported JSON schema', () => {
    const chart = schema.$defs.ChartSpec.properties;
    expect(keys(KEYS)).toEqual(keys(schema.properties));
    expect(keys(CHART_KEYS)).toEqual(keys(chart));
    expect(keys(VIEWS)).toEqual([...schema.properties.views.items.enum].sort());
    expect(keys(MEASURES)).toEqual([...schema.properties.measures.items.enum].sort());
    expect(keys(DIMENSIONS)).toEqual([...schema.properties.groupBy.items.enum].sort());
    expect(keys(CHART_TYPES)).toEqual([...chart.type.enum].sort());
  });

  it('reads the shared example with only known fields and values', () => {
    expect(keys(KEYS)).toEqual(expect.arrayContaining(keys(example)));
    expect(shared.views.every((v) => v in VIEWS)).toBe(true);
    expect(shared.measures.every((m) => m in MEASURES)).toBe(true);
    expect(shared.groupBy.every((d) => d in DIMENSIONS)).toBe(true);
    expect(keys(shared.filters).every((d) => d in DIMENSIONS)).toBe(true);
    expect(shared.chart && shared.chart.type in CHART_TYPES && shared.chart.x in DIMENSIONS).toBe(true);
    expect(shared.chart && shared.chart.y in MEASURES).toBe(true);
  });
});

describe('buildGridOptions', () => {
  const view: ViewSpec = { views: ['grid'], measures: ['pnl_daily'], groupBy: ['desk'], filters: {} };

  it('groups by groupBy then by the remaining grain', () => {
    expect(groupLevels(view)).toEqual(['desk', 'book', 'trader']);
    expect(groupLevels({ ...view, groupBy: ['trader'] })).toEqual(['trader', 'book']);
  });

  it('pins the grouping order so a patched ViewSpec regroups the grid', () => {
    const cols = buildGridOptions({ ...view, groupBy: ['book'] }, meta).columnDefs ?? [];
    expect(
      cols
        .filter((c) => 'rowGroup' in c && c.rowGroup)
        .map((c) => ['field' in c && c.field, 'rowGroupIndex' in c && c.rowGroupIndex]),
    ).toEqual([
      ['book', 0],
      ['trader', 1],
    ]);
  });

  it('sums every measure and adds a grand total row', () => {
    const options = buildGridOptions(view, meta);
    const measure = options.columnDefs?.find((c) => 'field' in c && c.field === 'pnl_daily');
    expect(measure).toMatchObject({ aggFunc: 'sum', headerName: 'PnL jour' });
    expect(options.grandTotalRow).toBe('bottom');
    expect(options.autoGroupColumnDef?.headerName).toBe('Desk › Book › Trader');
  });
});

describe('chart', () => {
  it('re-aggregates rows so the bars add up to the KPI total (missing closes excluded)', () => {
    const view: ViewSpec = { views: ['chart'], measures: ['pnl_daily'], groupBy: ['book'], filters: {} };
    const points = aggregate(rows, view);
    expect(points).toEqual([
      { name: 'EQ-PAR-01', y: 210 },
      { name: 'EQ-PAR-02', y: -25 },
    ]);
    expect(points.reduce((sum, p) => sum + p.y, 0)).toBe(185);
  });

  it('colors losses through a CSS class (styled mode, themeable)', () => {
    const view: ViewSpec = { views: ['chart'], measures: ['pnl_daily'], groupBy: ['book'], filters: {} };
    const options = buildChartOptions(view, rows, meta);
    const data = (options.series?.[0] as { data: { className: string }[] }).data;
    expect(data.map((p) => p.className)).toEqual(['pnl-positive', 'pnl-negative']);
  });

  it('draws a pie as columns when a slice is a loss (a pie cannot show it)', () => {
    const view: ViewSpec = {
      views: ['chart'],
      measures: ['pnl_daily'],
      groupBy: ['book'],
      filters: {},
      chart: { type: 'pie', x: 'book', y: 'pnl_daily' },
    };
    expect(buildChartOptions(view, rows, meta).chart?.type).toBe('column');
    expect(buildChartOptions(view, rows.slice(0, 2), meta).chart?.type).toBe('pie');
  });

  it('ends the waterfall with a computed total', () => {
    const options = buildWaterfallOptions([{ factor: 'delta', label: 'Delta', pnl: 200 }]);
    const data = (options.series?.[0] as { data: { isSum?: boolean }[] }).data;
    expect(data.at(-1)?.isSum).toBe(true);
  });
});
