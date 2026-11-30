import { describe, expect, it } from 'vitest';
import example from '../../catalog/view-spec.example.json';
import { aggregate, buildChartOptions, buildWaterfallOptions } from './build-chart-options';
import { buildGridOptions, groupLevels } from './build-grid-options';
import type { PnlMeta, PnlRow, ViewSpec } from './view-spec';

// The shared example must fit the TypeScript mirror (checked by `tsc` in the test target).
const shared: ViewSpec = example as ViewSpec;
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
  it('reads the shared example', () => {
    expect(shared.views).toEqual(['kpi', 'chart', 'grid']);
    expect(shared.chart?.x).toBe('desk');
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

  it('ends the waterfall with a computed total', () => {
    const options = buildWaterfallOptions([{ factor: 'delta', label: 'Delta', pnl: 200 }]);
    const data = (options.series?.[0] as { data: { isSum?: boolean }[] }).data;
    expect(data.at(-1)?.isSum).toBe(true);
  });
});
