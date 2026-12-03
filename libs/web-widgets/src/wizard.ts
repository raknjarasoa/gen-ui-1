/**
 * The wizard as pure functions: intent (WizardModel, filled by the user or the agent) <-> saved WidgetConfig.
 * Called by the wizard screen and by the LayoutStore when an agent delta arrives: one code path for both.
 */
import type { Display, Measure, Dimension, Presentation, WidgetConfig, WizardModel } from './contracts';

const MEASURES: Record<Measure, string> = { pnl_daily: 'PnL jour', pnl_mtd: 'PnL MTD', pnl_ytd: 'PnL YTD' };
const DIMENSIONS: Record<Dimension, string> = {
  business_line: 'métier',
  desk: 'desk',
  book: 'book',
  trader: 'trader',
  instrument: 'instrument',
};

/** "PnL jour / PnL MTD par desk › book · Equity Cash" */
export function defaultTitle(model: WizardModel): string {
  const what = `${model.measures.map((m) => MEASURES[m]).join(' / ')} par ${model.groupBy.map((d) => DIMENSIONS[d]).join(' › ')}`;
  const filters = Object.values(model.filters).flat().join(', ');
  return filters ? `${what} · ${filters}` : what;
}

export function configFromWizard(
  model: WizardModel,
  presentation: Presentation,
  display: Display,
): Omit<WidgetConfig, 'id'> {
  return {
    title: model.title || defaultTitle(model),
    visual: {
      type: model.type,
      display: model.type === 'table' ? 'grid' : display, // a table has no chart to switch to
      chartType: model.type === 'chart' ? (model.chartType ?? null) : null,
      presentation,
    },
    gridConfig: {
      datasource: model.datasource,
      measures: model.measures,
      groupBy: model.groupBy,
      filters: model.filters,
      asOf: model.asOf ?? null,
    },
  };
}

/** Reopens the wizard pre-filled, and gives the agent the same intent it would write. */
export function wizardFromConfig({ title, visual, gridConfig }: WidgetConfig): WizardModel {
  const { datasource, measures, groupBy, filters, asOf } = gridConfig;
  return { type: visual.type, datasource, measures, groupBy, filters, asOf, chartType: visual.chartType, title };
}

/** Next level when the user drills into a bar. */
const DRILL: Partial<Record<Dimension, Dimension>> = {
  business_line: 'desk',
  desk: 'book',
  book: 'trader',
  trader: 'instrument',
};

/** After a change (wizard, drill, agent): a derived title follows the widget, a title the user typed stays. */
export function keepTitle(before: WizardModel, after: WizardModel): WizardModel {
  const derived = before.title === defaultTitle({ ...before, title: null });
  return derived && after.title === before.title ? { ...after, title: null } : after;
}

/** A click on "Equity Cash": filter on it and, when the widget groups by that level only, go one level down. */
export function drillDown(model: WizardModel, dimension: Dimension, value: string): WizardModel {
  const next = DRILL[dimension];
  const groupBy = next && model.groupBy.join() === dimension ? [next] : model.groupBy;
  return keepTitle(model, { ...model, filters: { ...model.filters, [dimension]: [value] }, groupBy });
}
