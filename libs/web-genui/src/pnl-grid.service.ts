import { Injectable, signal } from '@angular/core';
import type { GridApi } from 'ag-grid-community';
import type { PnlRow } from './view-spec';

/** What the browser knows about the grid and the agent does not: the selection, and the CSV export. */
@Injectable({ providedIn: 'root' })
export class PnlGridState {
  readonly selected = signal<PnlRow[]>([]);
  private api?: GridApi<PnlRow>;

  attach(api: GridApi<PnlRow>): void {
    this.api = api;
  }

  /** The grid left the screen: nothing to export, nothing selected. */
  detach(api: GridApi<PnlRow>): void {
    if (this.api !== api) return;
    this.api = undefined;
    this.selected.set([]);
  }

  /** Browser tool `export_csv`: exports exactly what is visible (filters, columns, groups). */
  exportCsv(): boolean {
    this.api?.exportDataAsCsv({ fileName: 'pnl.csv' });
    return !!this.api;
  }
}
