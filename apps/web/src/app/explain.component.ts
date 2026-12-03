/**
 * The PnL explain the agent wrote in the state (AgentState.explain, a STATE_DELTA "add /explain"): a waterfall of
 * the factors, totals only. Shown on top of the page; closing it clears the explain the agent sees next time.
 */
import { ChangeDetectionStrategy, Component, ElementRef, effect, inject, viewChild } from '@angular/core';
import { buildWaterfallOptions, format } from '@genui/web-widgets';
import Highcharts from 'highcharts/esm/highcharts.js';
import 'highcharts/esm/highcharts-more.js'; // the waterfall series
import { LayoutStore } from './layout.store';

@Component({
  selector: 'app-explain',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (store.explain(); as e) {
      <section class="explain" aria-labelledby="explain-title">
        <header>
          <h3 id="explain-title">{{ e.title }}</h3>
          <span class="total" [class.pnl-negative]="(e.total ?? 0) < 0">{{ format(e.total) }}</span>
          <button type="button" class="btn ghost" aria-label="Fermer l’explication" (click)="store.explain.set(null)">
            ✕
          </button>
        </header>
        <div #chart class="chart" data-testid="waterfall"></div>
      </section>
    }
  `,
  styles: `
    .explain {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      box-shadow: var(--shadow);
      padding: 12px 16px;
    }
    header {
      display: flex;
      align-items: center;
      gap: 12px;
    }
    h3 {
      flex: 1;
      min-width: 0;
      margin: 0;
      font-size: 14px;
    }
    .total {
      font-weight: 650;
      font-variant-numeric: tabular-nums;
    }
    .chart {
      position: relative;
      height: 260px;
    }
  `,
})
export class ExplainComponent {
  protected readonly store = inject(LayoutStore);
  protected readonly format = format;
  private readonly host = viewChild<ElementRef<HTMLElement>>('chart');

  constructor() {
    effect((onCleanup) => {
      const explain = this.store.explain();
      const host = this.host();
      if (!explain || !host) return;
      const chart = Highcharts.chart(host.nativeElement, buildWaterfallOptions(explain.factors));
      const resize = new ResizeObserver(() => chart.reflow()); // side panes open and close
      resize.observe(host.nativeElement);
      onCleanup(() => (resize.disconnect(), chart.destroy()));
    });
  }
}
