/**
 * One widget: fetches its rows from app-api (POST /api/compute) once it scrolls into view, then draws a Highcharts
 * chart or an AG Grid through the builders. Rows go app-api -> here, and nowhere else: no agent sees them.
 * Every change (switch, drill, wizard, remove) goes through the LayoutStore, exactly like the agent's.
 */
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  afterNextRender,
  computed,
  effect,
  inject,
  input,
  linkedSignal,
  signal,
  viewChild,
} from '@angular/core';
import {
  buildChartOptions,
  buildGridOptions,
  configFromWizard,
  drillDown,
  wizardFromConfig,
  type ComputeResult,
  type Display,
  type PnlRow,
  type WidgetConfig,
} from '@genui/web-widgets';
import { AgGridAngular } from 'ag-grid-angular';
import { themeQuartz, type GridApi } from 'ag-grid-community';
import Highcharts from 'highcharts/esm/highcharts.js';
import 'highcharts/esm/modules/accessibility.js';
import { api } from './api';
import { LayoutStore } from './layout.store';

const THEME = themeQuartz.withParams({
  fontFamily: 'inherit',
  accentColor: 'var(--accent)',
  headerFontWeight: 600,
  borderColor: 'var(--border)',
  backgroundColor: 'var(--surface)',
  foregroundColor: 'var(--text)',
  headerBackgroundColor: 'var(--surface-2)',
});

@Component({
  selector: 'app-widget',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [AgGridAngular],
  templateUrl: './widget.component.html',
  styleUrl: './widget.component.css',
})
export class WidgetComponent {
  readonly id = input.required<string>();
  protected readonly store = inject(LayoutStore);
  protected readonly theme = THEME;
  protected readonly config = computed(() => this.store.draft()?.widgets[this.id()]?.config);
  protected readonly error = signal('');
  private readonly data = signal<{ query: string; result: ComputeResult } | null>(null);
  /** The gridConfig as a key: a visual change (switch, presentation) redraws, only a data change fetches again. */
  private readonly query = computed(() => JSON.stringify(this.config()?.gridConfig ?? null));
  private readonly ready = computed(() => {
    const config = this.config();
    const data = this.data();
    return config && data?.query === this.query() ? { config, data: data.result } : null;
  });
  /** What is drawn: config + matching rows. While new rows load, the previous drawing stays (no flicker). */
  protected readonly view = linkedSignal({
    source: this.ready,
    computation: (ready, previous?: { value: { config: WidgetConfig; data: ComputeResult } | null }) =>
      ready ?? previous?.value ?? null,
  });
  private readonly visible = signal(false);
  private readonly chartHost = viewChild<ElementRef<HTMLElement>>('chart');
  private readonly grid = signal<GridApi<PnlRow> | undefined>(undefined);

  constructor() {
    const host = inject(ElementRef<HTMLElement>);
    const destroyRef = inject(DestroyRef);
    // 200 widgets on a page: each one only fetches and draws once it comes near the viewport.
    afterNextRender(() => {
      const observer = new IntersectionObserver(
        ([e]) => e.isIntersecting && (this.visible.set(true), observer.disconnect()),
        { rootMargin: '300px' },
      );
      observer.observe(host.nativeElement);
      destroyRef.onDestroy(() => observer.disconnect());
    });
    effect((onCleanup) => {
      const query = this.query();
      if (!this.visible() || query === 'null') return;
      let stale = false; // a newer config was asked for in the meantime
      onCleanup(() => (stale = true));
      api<ComputeResult>('/compute', JSON.parse(query))
        .then((result) => stale || (this.data.set({ query, result }), this.error.set('')))
        .catch((e: Error) => stale || this.error.set(e.message));
    });
    effect((onCleanup) => {
      const view = this.view();
      const host = this.chartHost();
      if (!view || !host || view.config.visual.display !== 'chart') return;
      const options = buildChartOptions(view.config, view.data.rows, view.data.meta);
      options.plotOptions!.series!.point = { events: { click: (e) => this.drill(String(e.point.name)) } };
      const chart = Highcharts.chart(host.nativeElement, options);
      const resize = new ResizeObserver(() => chart.reflow()); // side panes open and close
      resize.observe(host.nativeElement);
      onCleanup(() => (resize.disconnect(), chart.destroy()));
    });
    effect((onCleanup) => {
      const id = this.id();
      if (!this.grid() || this.config()?.visual.display !== 'grid') return;
      this.store.exporters.set(id, () => this.exportCsv()); // the agent's export_csv: same code as the button
      onCleanup(() => this.store.exporters.delete(id));
    });
    effect(() => {
      const view = this.view();
      const grid = this.grid();
      if (view && grid && !grid.isDestroyed()) {
        grid.updateGridOptions({ ...buildGridOptions(view.config, view.data.meta), rowData: view.data.rows });
      }
    });
  }

  protected show(display: Display): void {
    const c = this.config()!;
    this.store.edit(c.id, { ...c, visual: { ...c.visual, display } });
  }

  /** A click on a bar: filter on it and go one level down. A manual edit, no agent involved. */
  private drill(value: string): void {
    const c = this.config()!;
    const model = drillDown(wizardFromConfig(c), c.gridConfig.groupBy[0], value);
    this.store.edit(c.id, { id: c.id, ...configFromWizard(model, c.visual.presentation, c.visual.display) });
  }

  protected onGridReady(api: GridApi<PnlRow>): void {
    this.grid.set(api);
  }

  protected onSelection(): void {
    const rows = this.grid()?.getSelectedRows() ?? [];
    this.store.selection.set(rows.map((r) => ({ book: r.book ?? '', trader: r.trader ?? '' })));
  }

  protected exportCsv(): void {
    this.grid()?.exportDataAsCsv({ fileName: `${this.config()?.title ?? 'widget'}.csv` });
  }

  protected missingText(data: ComputeResult): string {
    return data.missing.map((m) => `${m.book} · ${m.trader} · ${m.instrument} (${m.date})`).join('\n');
  }
}
