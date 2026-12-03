/**
 * TypeScript mirror of libs/contracts (Pydantic, the source): what the agent sees (AgentState) and may write
 * (WizardModel, Presentation). Plus WidgetConfig, the app's own saved form, which only TypeScript knows.
 * contracts.spec.ts checks every name against the exported schema and the shared example.
 */
export type Dimension = 'business_line' | 'desk' | 'book' | 'trader' | 'instrument';
export type Measure = 'pnl_daily' | 'pnl_mtd' | 'pnl_ytd';
export type ChartType = 'column' | 'bar' | 'line' | 'pie';
/** Named formats: format.ts maps each name to a function, which could not travel as JSON. */
export type Format = 'eur' | 'keur' | 'meur' | 'compact';
export type Display = 'chart' | 'grid';
export type Filters = Partial<Record<Dimension, string[]>>;

/** The wizard input (type › source › customisation), and what the agent writes to create a widget. */
export interface WizardModel {
  type: 'chart' | 'table';
  datasource: 'pnl';
  measures: Measure[];
  groupBy: Dimension[];
  filters: Filters;
  asOf?: string | null;
  chartType?: ChartType | null;
  title?: string | null;
}

export interface TooltipLine {
  field: Dimension | Measure;
  format?: Format;
}
export interface Tooltip {
  lines: TooltipLine[];
}
export interface YAxis {
  title?: string;
  format?: Format;
  min?: number;
  max?: number;
}
export interface XAxis {
  title?: string;
  sort?: 'name' | 'value_asc' | 'value_desc';
}
export interface GridPresentation {
  format?: Format;
  pinned?: Dimension[];
}
/** Settings with no screen: absent = default rendering. */
export interface Presentation {
  tooltip?: Tooltip;
  yAxis?: YAxis;
  xAxis?: XAxis;
  legend?: 'bottom' | 'right' | 'none';
  dataLabels?: boolean;
  grid?: GridPresentation;
}

/** One widget as the agent sees it. rev grows only on manual edits. */
export interface WidgetState {
  rev: number;
  display: Display;
  wizard: WizardModel;
  presentation: Presentation;
}
export interface Page {
  kind: 'vue' | 'cockpit';
  id: string;
  version?: number | null;
  dirty: boolean;
}
export interface Line {
  book: string;
  trader: string;
}
export interface Factor {
  factor: string;
  label: string;
  pnl: number;
}
export interface Explain {
  title: string;
  total: number | null;
  factors: Factor[];
}
/** Sent with every message (RunAgentInput.state); patched back by STATE_DELTA. */
export interface AgentState {
  page: Page;
  widgets: Record<string, WidgetState>;
  order: string[];
  selection: Line[];
  conflicts: string[];
  explain?: Explain | null;
}

/** What the app saves: a visual part and the gridConfig read by the compute API (POST /compute). */
export interface WidgetConfig {
  id: string;
  title: string;
  visual: { type: WizardModel['type']; display: Display; chartType: ChartType | null; presentation: Presentation };
  gridConfig: { datasource: 'pnl'; measures: Measure[]; groupBy: Dimension[]; filters: Filters; asOf: string | null };
}

/** One row of POST /api/compute (app-api), at the book x trader grain. Only the browser ever receives rows. */
export type PnlRow = Partial<Record<Dimension, string>> & Partial<Record<Measure, number | null>>;
/** Labels come from the semantic layer of app-api, not from the agent. */
export interface PnlMeta {
  currency: string;
  labels: Record<string, string | undefined>;
}
export interface ComputeResult {
  as_of: string;
  rows: PnlRow[];
  totals: Partial<Record<Measure, number | null>>;
  missing: { date: string; book: string; trader: string; instrument: string }[];
  meta: PnlMeta;
}
