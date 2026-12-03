import type { SeriesColumnOptions } from 'highcharts';
import { describe, expect, it } from 'vitest';
import { aggregate, buildChartOptions, buildWaterfallOptions } from './build-chart-options';
import { buildGridOptions, groupLevels } from './build-grid-options';
import type { PnlMeta, PnlRow, Presentation, WidgetConfig } from './contracts';
import { format } from './format';
import { configFromWizard, drillDown } from './wizard';

const meta: PnlMeta = {
  currency: 'EUR',
  labels: { desk: 'Desk', book: 'Book', trader: 'Trader', pnl_daily: 'PnL jour', pnl_mtd: 'PnL MTD' },
};
// The hand-checkable fixture (data/fixture/README.md), at the book x trader grain.
const rows: PnlRow[] = [
  { desk: 'Equity Cash', book: 'EQ-PAR-01', trader: 'Alice', pnl_daily: 130, pnl_mtd: 130 },
  { desk: 'Equity Cash', book: 'EQ-PAR-01', trader: 'Bob', pnl_daily: 80, pnl_mtd: 80 },
  { desk: 'Equity Cash', book: 'EQ-PAR-02', trader: 'Carol', pnl_daily: 20, pnl_mtd: 20 },
  { desk: 'Equity Cash', book: 'EQ-PAR-02', trader: 'Dave', pnl_daily: -45, pnl_mtd: -45 },
  { desk: 'Equity Cash', book: 'EQ-PAR-03', trader: 'Erin', pnl_daily: null, pnl_mtd: null },
];

function widget(presentation: Presentation = {}, change: Partial<WidgetConfig['gridConfig']> = {}): WidgetConfig {
  const model = { type: 'chart' as const, datasource: 'pnl' as const, measures: ['pnl_daily' as const] };
  const config = configFromWizard(
    { ...model, groupBy: ['book'], filters: {}, chartType: 'column' },
    presentation,
    'chart',
  );
  return { id: 'w-1', ...config, gridConfig: { ...config.gridConfig, ...change } };
}
const chart = (p: Presentation = {}, change = {}) => buildChartOptions(widget(p, change), rows, meta);
const points = (p: Presentation = {}) => (chart(p).series?.[0] as SeriesColumnOptions).data as { name: string }[];

describe('grid', () => {
  it('groups by groupBy then by the remaining grain, in a pinned order', () => {
    expect(groupLevels(['desk'])).toEqual(['desk', 'book', 'trader']);
    expect(groupLevels(['trader'])).toEqual(['trader', 'book']);
    const cols = buildGridOptions(widget({}, { groupBy: ['book'] }), meta).columnDefs ?? [];
    const grouped = cols.filter((c) => 'rowGroup' in c && c.rowGroup);
    expect(grouped.map((c) => 'rowGroupIndex' in c && c.rowGroupIndex)).toEqual([0, 1]);
  });

  it('sums every measure and adds a grand total row (equal to the app-api total)', () => {
    const options = buildGridOptions(widget(), meta);
    const measure = options.columnDefs?.find((c) => 'field' in c && c.field === 'pnl_daily');
    expect(measure).toMatchObject({ aggFunc: 'sum', headerName: 'PnL jour' });
    expect(options.grandTotalRow).toBe('bottom');
  });

  it('applies the grid presentation: number format and pinned group column', () => {
    const options = buildGridOptions(widget({ grid: { format: 'keur', pinned: ['book'] } }), meta);
    const measure = options.columnDefs?.find((c) => 'field' in c && c.field === 'pnl_daily');
    expect((measure as { valueFormatter: (p: { value: number }) => string }).valueFormatter({ value: 1500 })).toBe(
      format(1500, 'keur'),
    );
    expect(options.autoGroupColumnDef?.pinned).toBe('left');
    expect(buildGridOptions(widget(), meta).autoGroupColumnDef?.pinned).toBeNull();
  });
});

describe('chart', () => {
  it('re-aggregates rows so the bars add up to the total (missing closes excluded)', () => {
    const sums = aggregate(rows, 'book', ['pnl_daily']).map((p) => [p.name, p.values.pnl_daily]);
    expect(sums).toEqual([
      ['EQ-PAR-01', 210],
      ['EQ-PAR-02', -25],
      ['EQ-PAR-03', undefined],
    ]);
  });

  it('colors losses through a CSS class (styled mode, themeable)', () => {
    expect(points().map((p) => (p as { className?: string }).className)).toEqual([
      'pnl-positive',
      'pnl-negative',
      'pnl-positive',
    ]);
  });

  it('draws a pie as columns when a slice is a loss', () => {
    expect(
      buildChartOptions({ ...widget(), visual: { ...widget().visual, chartType: 'pie' } }, rows, meta).chart?.type,
    ).toBe('column');
    const gains = rows.slice(0, 2);
    expect(
      buildChartOptions({ ...widget(), visual: { ...widget().visual, chartType: 'pie' } }, gains, meta).chart?.type,
    ).toBe('pie');
  });

  it('draws one series per measure, with a legend', () => {
    const options = chart({}, { measures: ['pnl_daily', 'pnl_mtd'] });
    expect(options.series?.map((s) => s.name)).toEqual(['PnL jour', 'PnL MTD']);
    expect(options.legend?.enabled).toBe(true);
  });

  it('ends the waterfall with a computed total', () => {
    const data = (
      buildWaterfallOptions([{ factor: 'delta', label: 'Delta', pnl: 200 }]).series?.[0] as {
        data: { isSum?: boolean }[];
      }
    ).data;
    expect(data.at(-1)?.isSum).toBe(true);
  });
});

describe('chart presentation: each field changes the expected option', () => {
  it('yAxis: title, format, min, max', () => {
    const y = chart({ yAxis: { title: 'PnL (M€)', format: 'meur', min: 0, max: 500 } })
      .yAxis as Highcharts.YAxisOptions;
    expect([y.title?.text, y.min, y.max]).toEqual(['PnL (M€)', 0, 500]);
    const formatter = y.labels?.formatter as (ctx: { value: number }) => string;
    expect(formatter({ value: 2_000_000 })).toBe(format(2_000_000, 'meur'));
  });

  it('xAxis: title and sort', () => {
    expect((chart({ xAxis: { title: 'Books' } }).xAxis as Highcharts.XAxisOptions).title?.text).toBe('Books');
    expect(points({ xAxis: { sort: 'value_asc' } }).map((p) => p.name)).toEqual([
      'EQ-PAR-02',
      'EQ-PAR-03',
      'EQ-PAR-01',
    ]);
    expect(points({ xAxis: { sort: 'value_desc' } })[0].name).toBe('EQ-PAR-01');
  });

  it('legend: bottom, right, none', () => {
    expect(chart({ legend: 'bottom' }).legend).toEqual({ enabled: true });
    expect(chart({ legend: 'right' }).legend).toMatchObject({ enabled: true, align: 'right' });
    expect(chart({ legend: 'none' }).legend).toEqual({ enabled: false });
  });

  it('dataLabels', () => {
    const labels = (p: Presentation) => (chart(p).plotOptions?.series?.dataLabels as { enabled: boolean }).enabled;
    expect([labels({ dataLabels: true }), labels({})]).toEqual([true, false]);
  });

  it('tooltip: one line per field, measures in their named format', () => {
    const options = chart({ tooltip: { lines: [{ field: 'book' }, { field: 'pnl_daily', format: 'keur' }] } });
    const pointFormatter = options.tooltip?.pointFormatter as (this: unknown) => string;
    const point = { name: 'EQ-PAR-01', options: { custom: { pnl_daily: 210 } } };
    expect(pointFormatter.call(point)).toBe(`Book : <b>EQ-PAR-01</b><br/>PnL jour : <b>${format(210, 'keur')}</b>`);
  });
});

describe('drillDown', () => {
  const model = { type: 'chart' as const, datasource: 'pnl' as const, measures: ['pnl_daily' as const], filters: {} };

  it('filters on the clicked value and goes one level down; a derived title follows', () => {
    const next = drillDown({ ...model, groupBy: ['desk'], title: 'PnL jour par desk' }, 'desk', 'Equity Cash');
    expect(next).toMatchObject({ groupBy: ['book'], filters: { desk: ['Equity Cash'] }, title: null });
    expect(drillDown({ ...model, groupBy: ['desk'], title: 'Mon titre' }, 'desk', 'X').title).toBe('Mon titre');
  });

  it('keeps a multi-level grouping, only filters it', () => {
    expect(drillDown({ ...model, groupBy: ['desk', 'book'] }, 'desk', 'Delta One').groupBy).toEqual(['desk', 'book']);
  });
});
