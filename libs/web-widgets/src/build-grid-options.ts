/**
 * Grid builder: a WidgetConfig -> AG Grid options. Functions such as valueFormatter live here, in the browser:
 * they could not travel as JSON. Called by widget.component.ts.
 * AG Grid Enterprise groups the rows (groupBy, then the grain) and sums the measures, so the grand total row
 * equals the total computed by app-api.
 */
import type { ColDef, GridOptions } from 'ag-grid-community';
import type { Dimension, PnlMeta, PnlRow, WidgetConfig } from './contracts';
import { format } from './format';

/** Rows arrive at the book x trader grain (see grain() in apps/app-api/src/app_api/main.py). */
const GRAIN: Dimension[] = ['book', 'trader'];

/** groupBy first, then the remaining grain levels: desk › book › trader. */
export function groupLevels(groupBy: Dimension[]): Dimension[] {
  return [...groupBy, ...GRAIN.filter((d) => !groupBy.includes(d))];
}

export function buildGridOptions({ visual, gridConfig }: WidgetConfig, meta: PnlMeta): GridOptions<PnlRow> {
  const label = (key: string) => meta.labels[key] ?? key;
  const levels = groupLevels(gridConfig.groupBy);
  const grid = visual.presentation.grid;
  // rowGroupIndex is explicit: on an update, AG Grid would otherwise keep the previous grouping order.
  const grouped: ColDef<PnlRow>[] = levels.map((dim, i) => ({
    field: dim,
    headerName: label(dim),
    rowGroup: true,
    rowGroupIndex: i,
    hide: true,
  }));
  const measures: ColDef<PnlRow>[] = gridConfig.measures.map((m) => ({
    field: m,
    headerName: label(m),
    type: 'numericColumn',
    aggFunc: 'sum',
    minWidth: 120,
    valueFormatter: (p) => format(p.value as number | null, grid?.format),
    cellClassRules: { 'pnl-negative': (p) => typeof p.value === 'number' && p.value < 0 },
  }));
  return {
    columnDefs: [...grouped, ...measures],
    // Grouped dimensions all live in the group column: pinning one of them pins that column.
    autoGroupColumnDef: {
      headerName: levels.map(label).join(' › '),
      minWidth: 170,
      flex: 2,
      pinned: grid?.pinned?.length ? 'left' : null,
    },
    defaultColDef: { sortable: true, filter: true, resizable: true, flex: 1 },
    groupDefaultExpanded: 0,
    grandTotalRow: 'bottom',
    suppressAggFuncInHeader: true,
    rowSelection: { mode: 'multiRow', groupSelects: 'descendants', checkboxes: true, headerCheckbox: true },
    animateRows: true,
  };
}
