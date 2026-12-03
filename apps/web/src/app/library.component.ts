/**
 * The widget library: ready-made widgets kept by app-api (GET /api/library). "Ajouter" copies one into the page,
 * exactly what the agent's add_widget(ref) does. Opened from the page toolbar.
 */
import { ChangeDetectionStrategy, Component, ElementRef, inject, signal, viewChild } from '@angular/core';
import type { WidgetConfig } from '@genui/web-widgets';
import { api } from './api';
import { LayoutStore } from './layout.store';

export interface LibraryEntry {
  ref: string;
  title: string;
  config: Omit<WidgetConfig, 'id'>;
}

@Component({
  selector: 'app-library',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <button type="button" class="btn" (click)="open()">Bibliothèque</button>
    <dialog #dialog class="sheet" aria-labelledby="library-title">
      <header class="sheet-head"><h2 id="library-title">Bibliothèque de widgets</h2></header>
      <ul class="sheet-body entries">
        @for (e of entries(); track e.ref) {
          <li>
            <span class="entry">
              <b>{{ e.title }}</b>
              <small>{{ e.config.visual.type === 'chart' ? 'Graphique' : 'Table' }}</small>
            </span>
            <button type="button" class="btn" [attr.aria-label]="'Ajouter ' + e.title" (click)="add(e)">Ajouter</button>
          </li>
        }
      </ul>
      <footer class="sheet-foot">
        <button type="button" class="btn ghost" (click)="dialog.close()">Fermer</button>
      </footer>
    </dialog>
  `,
  styles: `
    .entries {
      list-style: none;
      margin: 0;
      display: grid;
      gap: 8px;
    }
    li {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 10px 12px;
      border: 1px solid var(--border);
      border-radius: 10px;
    }
    .entry {
      display: grid;
      gap: 2px;
    }
    small {
      color: var(--text-muted);
    }
  `,
})
export class LibraryComponent {
  private readonly store = inject(LayoutStore);
  protected readonly entries = signal<LibraryEntry[]>([]);
  private readonly dialog = viewChild.required<ElementRef<HTMLDialogElement>>('dialog');

  protected async open(): Promise<void> {
    this.entries.set(await api<LibraryEntry[]>('/library'));
    this.dialog().nativeElement.showModal();
  }

  protected add(entry: LibraryEntry): void {
    this.store.add(entry.config);
    this.dialog().nativeElement.close();
  }
}
