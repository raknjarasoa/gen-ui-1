/**
 * TypeScript mirror of libs/contracts (Pydantic ViewSpec). The shared example
 * libs/contracts/view-spec.example.json is type-checked against it in builders.spec.ts. Removed at step 4 of plan v5.
 */
import type { Dimension, Measure } from './contracts';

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
