import type { ColDef, GridOptions } from 'ag-grid-community';
import { formatEur } from './format';
import type { Dimension } from './contracts';
import type { PnlMeta, PnlRow, ViewSpec } from './view-spec';

/** Rows arrive at the book x trader grain (see ViewSpec.data_dimensions in libs/contracts). */
const GRAIN: Dimension[] = ['book', 'trader'];

/** groupBy first, then the remaining grain levels: desk › book › trader. */
export function groupLevels(view: ViewSpec): Dimension[] {
  return [...view.groupBy, ...GRAIN.filter((d) => !view.groupBy.includes(d))];
}

/**
 * The deterministic builder: ViewSpec (written by the LLM) -> AG Grid options (written by code).
 * Functions such as valueFormatter live here, in the browser: they could not travel as JSON.
 *
 * AG Grid Enterprise groups the rows (groupBy, then the grain) and sums the measures,
 * so the grand total row equals the KPI total computed by DuckDB.
 */
export function buildGridOptions(view: ViewSpec, meta: PnlMeta): GridOptions<PnlRow> {
  const label = (key: string) => meta.labels[key] ?? key;
  const levels = groupLevels(view);
  // rowGroupIndex is explicit: on an update, AG Grid would otherwise keep the previous grouping order.
  const grouped: ColDef<PnlRow>[] = levels.map((dim, i) => ({
    field: dim,
    headerName: label(dim),
    rowGroup: true,
    rowGroupIndex: i,
    hide: true,
  }));
  const measures: ColDef<PnlRow>[] = view.measures.map((m) => ({
    field: m,
    headerName: label(m),
    type: 'numericColumn',
    aggFunc: 'sum',
    minWidth: 120,
    valueFormatter: (p) => formatEur(p.value as number | null),
    cellClassRules: { 'pnl-negative': (p) => typeof p.value === 'number' && p.value < 0 },
  }));
  return {
    columnDefs: [...grouped, ...measures],
    autoGroupColumnDef: { headerName: levels.map(label).join(' › '), minWidth: 170, flex: 2 },
    defaultColDef: { sortable: true, filter: true, resizable: true, flex: 1 },
    groupDefaultExpanded: 0,
    grandTotalRow: 'bottom',
    suppressAggFuncInHeader: true,
    rowSelection: { mode: 'multiRow', groupSelects: 'descendants', checkboxes: true, headerCheckbox: true },
    animateRows: true,
  };
}
