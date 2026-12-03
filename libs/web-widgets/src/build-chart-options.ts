import type { Options, PointOptionsObject } from 'highcharts';
import { formatCompactEur, formatEur } from './format';
import type { Factor } from './contracts';
import type { PnlMeta, PnlRow, ViewSpec } from './view-spec';

/** Sum the measure by the chart dimension. Rows come at a finer grain, so the chart re-aggregates. */
export function aggregate(rows: PnlRow[], view: ViewSpec): { name: string; y: number }[] {
  const chart = view.chart ?? { type: 'column', x: view.groupBy[0], y: view.measures[0] };
  const sums = new Map<string, number>();
  for (const row of rows) {
    const key = row[chart.x] ?? '—';
    const value = row[chart.y];
    if (typeof value === 'number') sums.set(key, (sums.get(key) ?? 0) + value);
  }
  return [...sums].map(([name, y]) => ({ name, y: Math.round(y * 100) / 100 }));
}

export function buildChartOptions(view: ViewSpec, rows: PnlRow[], meta: PnlMeta): Options {
  const spec = view.chart ?? { type: 'column' as const, x: view.groupBy[0], y: view.measures[0] };
  const points: PointOptionsObject[] = aggregate(rows, view).map((p) => ({
    ...p,
    className: p.y < 0 ? 'pnl-negative' : 'pnl-positive',
  }));
  // A pie cannot show a loss (Highcharts drops negative slices): signed PnL falls back to columns.
  const chart = spec.type === 'pie' && points.some((p) => (p.y ?? 0) < 0) ? { ...spec, type: 'column' as const } : spec;
  const label = (key: string) => meta.labels[key] ?? key;
  return {
    chart: { type: chart.type, height: 280, styledMode: true },
    title: { text: undefined },
    credits: { enabled: false },
    legend: { enabled: false },
    accessibility: { description: `${label(chart.y)} par ${label(chart.x)}` },
    xAxis: { type: 'category', title: { text: label(chart.x) } },
    yAxis: {
      title: { text: `${label(chart.y)} (EUR)` },
      labels: { formatter: (ctx) => formatCompactEur(Number(ctx.value)) },
    },
    tooltip: {
      pointFormatter: function () {
        return `<b>${formatEur(this.y)}</b>`;
      },
    },
    plotOptions: { series: { cursor: 'pointer' } },
    series: [{ type: chart.type, name: label(chart.y), data: points }],
  } as Options;
}

/** Waterfall of the PnL explain factors, ending with the total. */
export function buildWaterfallOptions(factors: Factor[]): Options {
  return {
    chart: { type: 'waterfall', height: 300, styledMode: true },
    title: { text: undefined },
    credits: { enabled: false },
    legend: { enabled: false },
    accessibility: { description: 'Décomposition du PnL par facteur' },
    xAxis: { type: 'category' },
    yAxis: { title: { text: 'EUR' }, labels: { formatter: (ctx) => formatCompactEur(Number(ctx.value)) } },
    tooltip: {
      pointFormatter: function () {
        return `<b>${formatEur(this.y)}</b>`;
      },
    },
    series: [
      {
        type: 'waterfall',
        name: 'PnL',
        data: [
          ...factors.map((f) => ({ name: f.label, y: f.pnl, className: f.pnl < 0 ? 'pnl-negative' : 'pnl-positive' })),
          { name: 'Total', isSum: true, className: 'pnl-total' },
        ],
      },
    ],
  } as Options;
}
