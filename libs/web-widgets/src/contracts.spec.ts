import { describe, expect, it } from 'vitest';
import example from '../../contracts/agent-state.example.json';
import schema from '../../contracts/agent-state.schema.json';
import type * as C from './contracts';
import { configFromWizard, defaultTitle, wizardFromConfig } from './wizard';

// Every key of every TypeScript mirror type, listed exhaustively: `satisfies Record<keyof T, 1>` makes `tsc`
// (run by the test target) reject a missing or extra key, and the test compares them with the Python schema.
type Keys<T> = Record<keyof T, 1>;
const SHAPES = {
  AgentState: { page: 1, widgets: 1, order: 1, selection: 1, conflicts: 1, explain: 1 } satisfies Keys<C.AgentState>,
  Page: { kind: 1, id: 1, version: 1, dirty: 1 } satisfies Keys<C.Page>,
  WidgetState: { rev: 1, display: 1, wizard: 1, presentation: 1 } satisfies Keys<C.WidgetState>,
  WizardModel: {
    ...{ type: 1, datasource: 1, measures: 1, groupBy: 1 },
    ...{ filters: 1, asOf: 1, chartType: 1, title: 1 },
  } satisfies Keys<C.WizardModel>,
  Presentation: {
    ...{ tooltip: 1, yAxis: 1, xAxis: 1 },
    ...{ legend: 1, dataLabels: 1, grid: 1 },
  } satisfies Keys<C.Presentation>,
  Tooltip: { lines: 1 } satisfies Keys<C.Tooltip>,
  TooltipLine: { field: 1, format: 1 } satisfies Keys<C.TooltipLine>,
  YAxis: { title: 1, format: 1, min: 1, max: 1 } satisfies Keys<C.YAxis>,
  XAxis: { title: 1, sort: 1 } satisfies Keys<C.XAxis>,
  GridPresentation: { format: 1, pinned: 1 } satisfies Keys<C.GridPresentation>,
  Line: { book: 1, trader: 1 } satisfies Keys<C.Line>,
  Factor: { factor: 1, label: 1, pnl: 1 } satisfies Keys<C.Factor>,
  Explain: { title: 1, total: 1, factors: 1 } satisfies Keys<C.Explain>,
};
const MEASURES = { pnl_daily: 1, pnl_mtd: 1, pnl_ytd: 1 } satisfies Record<C.Measure, 1>;
const DIMENSIONS = { business_line: 1, desk: 1, book: 1, trader: 1, instrument: 1 } satisfies Record<C.Dimension, 1>;
const CHART_TYPES = { column: 1, bar: 1, line: 1, pie: 1 } satisfies Record<C.ChartType, 1>;
const FORMATS = { eur: 1, keur: 1, meur: 1, compact: 1 } satisfies Record<C.Format, 1>;
const keys = (o: object) => Object.keys(o).sort();
const defs = schema.$defs;

describe('contracts shared with Python', () => {
  it('have the same fields as the exported JSON schema', () => {
    for (const [name, shape] of Object.entries(SHAPES)) {
      const properties = name === 'AgentState' ? schema.properties : defs[name as keyof typeof defs].properties;
      expect(keys(shape), name).toEqual(keys(properties));
    }
  });

  it('have the same allowed values', () => {
    const wizard = defs.WizardModel.properties;
    expect(keys(MEASURES)).toEqual([...wizard.measures.items.enum].sort());
    expect(keys(DIMENSIONS)).toEqual([...wizard.groupBy.items.enum].sort());
    expect(keys(CHART_TYPES)).toEqual([...wizard.chartType.anyOf[0].enum!].sort());
    expect(keys(FORMATS)).toEqual([...defs.YAxis.properties.format.anyOf[0].enum!].sort());
  });

  it('read the shared example with known fields and values only', () => {
    expect(keys(SHAPES.AgentState)).toEqual(expect.arrayContaining(keys(example)));
    for (const widget of Object.values(example.widgets)) {
      const { wizard, presentation } = widget as unknown as C.WidgetState;
      expect(keys(SHAPES.WidgetState)).toEqual(expect.arrayContaining(keys(widget)));
      expect(keys(SHAPES.WizardModel)).toEqual(expect.arrayContaining(keys(wizard)));
      expect(keys(SHAPES.Presentation)).toEqual(expect.arrayContaining(keys(presentation)));
      expect(wizard.measures.every((m) => m in MEASURES)).toBe(true);
      expect([...wizard.groupBy, ...keys(wizard.filters)].every((d) => d in DIMENSIONS)).toBe(true);
    }
  });
});

describe('wizard', () => {
  const model: C.WizardModel = {
    type: 'chart',
    datasource: 'pnl',
    measures: ['pnl_daily'],
    groupBy: ['book'],
    filters: { desk: ['Equity Cash'] },
    asOf: null,
    chartType: 'bar',
    title: 'PnL jour par book',
  };
  const config = (m: C.WizardModel, display: C.Display = 'chart'): C.WidgetConfig => ({
    id: 'w-1',
    ...configFromWizard(m, {}, display),
  });

  it('reopens pre-filled with exactly what was entered', () => {
    expect(wizardFromConfig(config(model))).toEqual(model);
    for (const w of Object.values(example.widgets)) {
      const m = { asOf: null, chartType: null, ...(w.wizard as C.WizardModel) };
      expect(wizardFromConfig(config(m, w.display as C.Display))).toEqual(m);
    }
  });

  it('derives a title when none is given', () => {
    expect(config({ ...model, title: null }).title).toBe('PnL jour par book · Equity Cash');
    expect(defaultTitle({ ...model, measures: ['pnl_daily', 'pnl_mtd'], groupBy: ['desk', 'book'], filters: {} })).toBe(
      'PnL jour / PnL MTD par desk › book',
    );
  });

  it('shows a table as a grid, without a chart type', () => {
    const table = config({ ...model, type: 'table', chartType: null }, 'chart');
    expect(table.visual).toMatchObject({ display: 'grid', chartType: null });
  });

  it('splits the intent into the visual part and the gridConfig read by the compute API', () => {
    expect(config(model).gridConfig).toEqual({
      datasource: 'pnl',
      measures: ['pnl_daily'],
      groupBy: ['book'],
      filters: { desk: ['Equity Cash'] },
      asOf: null,
    });
  });
});
