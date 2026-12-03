import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  afterNextRender,
  computed,
  effect,
  inject,
  viewChild,
} from '@angular/core';
import { A2uiRendererService, CatalogComponent } from '@a2ui/angular/v0_9';
import { DynamicValueSchema } from '@a2ui/web_core/v0_9';
import type { ComponentApi } from '@a2ui/web_core/v0_9';
import { AgGridAngular } from 'ag-grid-angular';
import { themeQuartz, type GridApi, type GridReadyEvent } from 'ag-grid-community';
import Highcharts from 'highcharts/esm/highcharts.js';
import 'highcharts/esm/highcharts-more.js'; // waterfall series
import 'highcharts/esm/modules/accessibility.js';
import { z } from 'zod';
import { buildChartOptions, buildWaterfallOptions } from './build-chart-options';
import { buildGridOptions } from './build-grid-options';
import { formatEur } from './format';
import { PnlGridState } from './pnl-grid.service';
import type { Factor } from './contracts';
import type { PnlMeta, PnlRow, ViewSpec } from './view-spec';

/* ---- Catalog APIs: what an agent may send. Every prop is a binding to the A2UI data model. ---- */
const bound = { view: DynamicValueSchema, rows: DynamicValueSchema, meta: DynamicValueSchema };
export const KpiApi = {
  name: 'Kpi',
  schema: z.object({
    view: DynamicValueSchema,
    totals: DynamicValueSchema,
    meta: DynamicValueSchema,
    missing: DynamicValueSchema,
  }),
} satisfies ComponentApi;
export const PnlChartApi = { name: 'PnlChart', schema: z.object(bound) } satisfies ComponentApi;
export const PnlGridApi = { name: 'PnlGrid', schema: z.object(bound) } satisfies ComponentApi;
export const WaterfallApi = {
  name: 'Waterfall',
  schema: z.object({ factors: DynamicValueSchema, total: DynamicValueSchema }),
} satisfies ComponentApi;

const EMPTY_META: PnlMeta = { currency: 'EUR', labels: {} };

/** A bound prop resolved from the A2UI data model. The catalog schema already validated its shape. */
function read<T>(prop: { value(): unknown } | undefined, fallback: T): T {
  return (prop?.value() ?? fallback) as T;
}

/** Highcharts only reflows on window resize: also follow the container (side panes opening). */
function reflowOnResize(host: () => ElementRef<HTMLElement>, chart: () => Highcharts.Chart | undefined): void {
  const destroyRef = inject(DestroyRef); // must be read in the injection context (the constructor)
  afterNextRender(() => {
    const observer = new ResizeObserver(() => chart()?.reflow());
    observer.observe(host().nativeElement);
    destroyRef.onDestroy(() => observer.disconnect());
  });
}

/* ---- Kpi: one tile per measure, read from the same totals as the grid and the chart. ---- */
@Component({
  selector: 'genui-kpi',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="kpis" role="list">
      @for (m of view()?.measures ?? []; track m) {
        <div class="kpi" role="listitem" [class.negative]="(totals()[m] ?? 0) < 0">
          <span class="kpi-label">{{ meta().labels[m] ?? m }}</span>
          <span class="kpi-value" [attr.data-testid]="'kpi-' + m">{{ format(totals()[m]) }}</span>
        </div>
      }
      @if (missing().length) {
        <div class="kpi warning" role="listitem">
          <span class="kpi-label">Lignes sans cours</span>
          <span class="kpi-value">{{ missing().length }}</span>
          <span class="kpi-hint">{{ missingText() }}</span>
        </div>
      }
    </div>
  `,
})
export class KpiComponent extends CatalogComponent<typeof KpiApi> {
  protected readonly view = computed(() => read<ViewSpec | undefined>(this.props().view, undefined));
  protected readonly totals = computed(() => read<Record<string, number | null>>(this.props().totals, {}));
  protected readonly meta = computed(() => read<PnlMeta>(this.props().meta, EMPTY_META));
  protected readonly missing = computed(() => read<PnlRow[]>(this.props().missing, []));
  protected readonly missingText = computed(() =>
    this.missing()
      .map((r) => `${r.book} · ${r.trader} · ${r.instrument}`)
      .join(', '),
  );
  protected readonly format = formatEur;
}

/* ---- PnlChart: Highcharts built from the ViewSpec; a click on a bar dispatches an A2UI "drill" action. ---- */
@Component({
  selector: 'genui-pnl-chart',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `<div #host class="chart" data-testid="pnl-chart"></div>`,
})
export class PnlChartComponent extends CatalogComponent<typeof PnlChartApi> {
  private readonly host = viewChild.required<ElementRef<HTMLElement>>('host');
  private readonly renderer = inject(A2uiRendererService);
  private chart?: Highcharts.Chart;

  constructor() {
    super();
    effect((onCleanup) => {
      const view = read<ViewSpec | undefined>(this.props().view, undefined);
      const rows = read<PnlRow[]>(this.props().rows, []);
      const meta = read<PnlMeta>(this.props().meta, EMPTY_META);
      if (!view) return;
      const options = buildChartOptions(view, rows, meta);
      const dimension = view.chart?.x ?? view.groupBy[0];
      options.plotOptions = {
        series: { cursor: 'pointer', point: { events: { click: (e) => this.drill(dimension, String(e.point.name)) } } },
      };
      this.chart?.destroy();
      this.chart = Highcharts.chart(this.host().nativeElement, options);
      onCleanup(() => (this.chart = this.chart?.destroy() as undefined));
    });
    reflowOnResize(this.host, () => this.chart);
  }

  private drill(dimension: string, value: string): void {
    const surface = this.renderer.surfaceGroup.getSurface(this.surfaceId());
    void surface?.dispatchAction({ event: { name: 'drill', context: { dimension, value } } }, this.componentId());
  }
}

/* ---- PnlGrid: AG Grid Enterprise, options produced by the deterministic builder. ---- */
@Component({
  selector: 'genui-pnl-grid',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [AgGridAngular],
  template: `
    <ag-grid-angular
      class="grid"
      data-testid="pnl-grid"
      [theme]="theme"
      [domLayout]="'autoHeight'"
      (gridReady)="onReady($event)"
      (selectionChanged)="onSelection()"
    />
  `,
})
export class PnlGridComponent extends CatalogComponent<typeof PnlGridApi> {
  protected readonly theme = themeQuartz.withParams({
    fontFamily: 'inherit',
    accentColor: 'var(--accent)',
    headerFontWeight: 600,
    borderColor: 'var(--border)',
    backgroundColor: 'var(--surface)',
    foregroundColor: 'var(--text)',
    headerBackgroundColor: 'var(--surface-2)',
    autoHeightMinBodyHeight: 0, // the grand total row is always there: no blank band under short grids
  });
  private readonly state = inject(PnlGridState);
  private gridApi?: GridApi<PnlRow>;

  constructor() {
    super();
    inject(DestroyRef).onDestroy(() => this.gridApi && this.state.detach(this.gridApi));
    effect(() => {
      const view = read<ViewSpec | undefined>(this.props().view, undefined);
      const rows = read<PnlRow[]>(this.props().rows, []);
      const meta = read<PnlMeta>(this.props().meta, EMPTY_META);
      if (view && this.gridApi) this.gridApi.updateGridOptions({ ...buildGridOptions(view, meta), rowData: rows });
    });
  }

  protected onReady(event: GridReadyEvent<PnlRow>): void {
    this.gridApi = event.api;
    this.state.attach(event.api);
    const view = read<ViewSpec | undefined>(this.props().view, undefined);
    const meta = read<PnlMeta>(this.props().meta, EMPTY_META);
    if (view) {
      event.api.updateGridOptions({ ...buildGridOptions(view, meta), rowData: read<PnlRow[]>(this.props().rows, []) });
    }
  }

  protected onSelection(): void {
    this.state.selected.set(this.gridApi?.getSelectedRows() ?? []);
  }
}

/* ---- Waterfall: PnL explain factors. ---- */
@Component({
  selector: 'genui-waterfall',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `<div #host class="chart" data-testid="waterfall"></div>`,
})
export class WaterfallComponent extends CatalogComponent<typeof WaterfallApi> {
  private readonly host = viewChild.required<ElementRef<HTMLElement>>('host');
  private chart?: Highcharts.Chart;

  constructor() {
    super();
    effect((onCleanup) => {
      const factors = read<Factor[]>(this.props().factors, []);
      this.chart = Highcharts.chart(this.host().nativeElement, buildWaterfallOptions(factors));
      onCleanup(() => (this.chart = this.chart?.destroy() as undefined));
    });
    reflowOnResize(this.host, () => this.chart);
  }
}
