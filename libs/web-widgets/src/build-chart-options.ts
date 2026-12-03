/**
 * Chart builder: a WidgetConfig (from the wizard, a click or the agent) + its rows -> Highcharts options.
 * Presentation names (formats, legend, sort...) become options and functions here, in the browser.
 * Called by widget.component.ts; the waterfall by the explain panel (page.component.ts).
 */
import type { Options, Point as HighchartsPoint } from 'highcharts';
import type { Dimension, Factor, Measure, PnlMeta, PnlRow, Presentation, TooltipLine, WidgetConfig } from './contracts';
import { format } from './format';

export interface Point {
  name: string;
  values: Partial<Record<Measure, number>>;
}

/** Sum each measure by one dimension: rows come at a finer grain (book x trader), so the chart re-aggregates. */
export function aggregate(rows: PnlRow[], dimension: Dimension, measures: Measure[]): Point[] {
  const points = new Map<string, Point>();
  for (const row of rows) {
    const name = row[dimension] ?? '—';
    const point = points.get(name) ?? { name, values: {} };
    for (const m of measures) {
      const value = row[m];
      if (typeof value === 'number') point.values[m] = Math.round(((point.values[m] ?? 0) + value) * 100) / 100;
    }
    points.set(name, point);
  }
  return [...points.values()];
}

function sort(points: Point[], measure: Measure, order: NonNullable<Presentation['xAxis']>['sort']): Point[] {
  const value = (p: Point) => p.values[measure] ?? 0;
  if (order === 'value_desc') return [...points].sort((a, b) => value(b) - value(a));
  if (order === 'value_asc') return [...points].sort((a, b) => value(a) - value(b));
  if (order === 'name') return [...points].sort((a, b) => a.name.localeCompare(b.name, 'fr'));
  return points; // rows already come ordered by the backend
}

function legend(position: Presentation['legend'], series: number): Options['legend'] {
  if (position === 'none' || (!position && series < 2)) return { enabled: false };
  if (position === 'right') return { enabled: true, layout: 'vertical', align: 'right', verticalAlign: 'middle' };
  return { enabled: true };
}

/** One tooltip line per Presentation line. A dimension line shows the bar's category (points are aggregated). */
function tooltipLine(point: HighchartsPoint, line: TooltipLine, x: Dimension, label: (k: string) => string): string {
  const values = (point.options.custom ?? {}) as Point['values'];
  if (line.field === x) return `${label(x)} : <b>${point.name}</b>`;
  if (line.field in values)
    return `${label(line.field)} : <b>${format(values[line.field as Measure], line.format)}</b>`;
  return '';
}

export function buildChartOptions({ visual, gridConfig }: WidgetConfig, rows: PnlRow[], meta: PnlMeta): Options {
  const p = visual.presentation;
  const x = gridConfig.groupBy[0];
  const label = (key: string) => meta.labels[key] ?? key;
  const points = sort(aggregate(rows, x, gridConfig.measures), gridConfig.measures[0], p.xAxis?.sort);
  // A pie cannot show a loss (Highcharts drops negative slices), nor several measures: it falls back to columns.
  const pieFits =
    gridConfig.measures.length === 1 && points.every((pt) => (pt.values[gridConfig.measures[0]] ?? 0) >= 0);
  const type = visual.chartType === 'pie' && !pieFits ? 'column' : (visual.chartType ?? 'column');
  const yFormat = p.yAxis?.format ?? 'compact';
  const lines = p.tooltip?.lines;
  return {
    chart: { type, styledMode: true, spacingRight: 24 }, // room for the last axis label ("500 k €")
    title: { text: undefined },
    credits: { enabled: false },
    legend: legend(p.legend, gridConfig.measures.length),
    accessibility: { description: `${gridConfig.measures.map(label).join(', ')} par ${label(x)}` },
    xAxis: { type: 'category', title: { text: p.xAxis?.title ?? label(x) } },
    yAxis: {
      title: { text: p.yAxis?.title ?? 'EUR' },
      min: p.yAxis?.min,
      max: p.yAxis?.max,
      labels: { formatter: (ctx) => format(Number(ctx.value), yFormat) },
    },
    tooltip: {
      headerFormat: lines ? '' : undefined,
      pointFormatter: function () {
        if (!lines) return `${this.series.name} : <b>${format(this.y)}</b>`;
        return lines
          .map((line) => tooltipLine(this, line, x, label))
          .filter(Boolean)
          .join('<br/>');
      },
    },
    plotOptions: {
      series: {
        cursor: 'pointer',
        dataLabels: { enabled: !!p.dataLabels, formatter: (ctx) => format(Number(ctx.y), yFormat) },
      },
    },
    series: gridConfig.measures.map((m) => ({
      type,
      name: label(m),
      data: points.map((pt) => ({
        name: pt.name,
        y: pt.values[m] ?? null,
        custom: pt.values,
        // One measure: color by sign. Several: each series keeps its theme color, so they stay distinguishable.
        className:
          gridConfig.measures.length > 1 ? undefined : (pt.values[m] ?? 0) < 0 ? 'pnl-negative' : 'pnl-positive',
      })),
    })),
  } as Options;
}

/** Waterfall of the PnL explain factors, ending with the total. */
export function buildWaterfallOptions(factors: Factor[]): Options {
  return {
    chart: { type: 'waterfall', styledMode: true },
    title: { text: undefined },
    credits: { enabled: false },
    legend: { enabled: false },
    accessibility: { description: 'Décomposition du PnL par facteur' },
    xAxis: { type: 'category' },
    yAxis: { title: { text: 'EUR' }, labels: { formatter: (ctx) => format(Number(ctx.value), 'compact') } },
    tooltip: {
      pointFormatter: function () {
        return `<b>${format(this.y)}</b>`;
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
