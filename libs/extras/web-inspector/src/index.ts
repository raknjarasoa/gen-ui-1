import { ChangeDetectionStrategy, Component, Injectable, computed, input, output, signal } from '@angular/core';
import { DatePipe, JsonPipe } from '@angular/common';

/** One raw protocol event as received by the browser (AG-UI event, applied STATE_DELTA, browser action...). */
export interface InspectedEvent {
  at: number;
  runId: string;
  channel: 'ag-ui' | 'state' | 'action' | 'error';
  type: string;
  summary: string;
  payload: unknown;
}

/** Optional extra: collects protocol events. The app works the same if nothing records into it. */
@Injectable({ providedIn: 'root' })
export class InspectorService {
  readonly events = signal<InspectedEvent[]>([]);

  record(event: Omit<InspectedEvent, 'at'>): void {
    this.events.update((list) => [...list.slice(-499), { ...event, at: Date.now() }]);
  }

  clear(): void {
    this.events.set([]);
  }
}

@Component({
  selector: 'inspector-panel',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [DatePipe, JsonPipe],
  template: `
    <header class="inspector-head">
      <h2>Inspecteur de protocole</h2>
      <span class="count">{{ shown().length }} événements</span>
      <div class="filters" role="group" aria-label="Filtrer par canal">
        @for (c of channels; track c) {
          <button type="button" class="chip" [class.active]="channel() === c" (click)="channel.set(c)">{{ c }}</button>
        }
      </div>
      <button type="button" class="ghost" (click)="clear.emit()">Vider</button>
      <button type="button" class="ghost" aria-label="Fermer l'inspecteur" (click)="close.emit()">✕</button>
    </header>
    <ol class="events">
      @for (e of shown(); track $index) {
        <li>
          <details>
            <summary>
              <time>{{ e.at | date: 'HH:mm:ss.SSS' }}</time>
              <span class="channel {{ e.channel }}">{{ e.channel }}</span>
              <b>{{ e.type }}</b>
              <span class="summary">{{ e.summary }}</span>
              <span class="run">{{ e.runId }}</span>
            </summary>
            <pre>{{ e.payload | json }}</pre>
          </details>
        </li>
      } @empty {
        <li class="empty">
          Posez une question : chaque événement AG-UI, chaque STATE_DELTA appliqué ou refusé et chaque action du
          navigateur apparaîtra ici.
        </li>
      }
    </ol>
  `,
})
export class InspectorPanelComponent {
  readonly events = input.required<InspectedEvent[]>();
  readonly close = output<void>();
  readonly clear = output<void>();
  protected readonly channels = ['tous', 'ag-ui', 'state', 'action', 'error'] as const;
  protected readonly channel = signal<(typeof this.channels)[number]>('tous');
  protected readonly shown = computed(() =>
    [...this.events()].reverse().filter((e) => this.channel() === 'tous' || e.channel === this.channel()),
  );
}
