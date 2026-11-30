/**
 * TypeScript mirror of libs/catalog (Pydantic ViewSpec). The shared example
 * libs/catalog/view-spec.example.json is type-checked against it in view-spec.spec.ts.
 */
export type Dimension = 'business_line' | 'desk' | 'book' | 'trader' | 'instrument';
export type Measure = 'pnl_daily' | 'pnl_mtd' | 'pnl_ytd';
export type View = 'kpi' | 'chart' | 'grid';

export interface ChartSpec {
  type: 'column' | 'bar' | 'line' | 'pie';
  x: Dimension;
  y: Measure;
}

export interface ViewSpec {
  views: View[];
  measures: Measure[];
  groupBy: Dimension[];
  filters: Partial<Record<Dimension, string[]>>;
  asOf?: string;
  chart?: ChartSpec;
}

/** Metadata sent by the data agent next to the rows (labels come from the semantic layer, not the LLM). */
export interface PnlMeta {
  currency: string;
  labels: Record<string, string | undefined>;
}

export type PnlRow = Partial<Record<Dimension, string>> & Partial<Record<Measure, number | null>>;

export interface Factor {
  factor: string;
  label: string;
  pnl: number;
}
