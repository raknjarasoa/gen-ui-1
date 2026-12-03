import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  computed,
  effect,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { AgentService } from './agent.service';
import { LayoutStore } from './layout.store';

/** The demo scenarios (docs/plan-v5.html, section 1), by page: each one has a replay answer in the cassette. */
const SUGGESTIONS = {
  vue: [
    'passe en graphique, par trader',
    'combien fait le PnL jour par desk ?',
    'exporte ce tableau',
    'enregistre le layout sous « clôture »',
    'ouvre le cockpit eqd',
  ],
  cockpit: [
    'ajoute le PnL YTD par desk depuis la bibliothèque et retire les widgets MTD',
    'crée un graphique en barres du PnL jour par book, Equity Cash seulement',
    'dans les tooltips, montre le desk et le PnL en k€ ; axe Y à partir de 0',
    'pourquoi EQD-PAR-03 perd 2 M ?',
    'prépare un widget du PnL MTD par trader, je finirai',
    'ouvre le cockpit stress',
  ],
};

@Component({
  selector: 'app-chat',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './chat.html',
  styleUrl: './chat.css',
})
export class Chat {
  protected readonly agent = inject(AgentService);
  protected readonly store = inject(LayoutStore);
  protected readonly suggestions = computed(() => SUGGESTIONS[this.store.draft()?.page.kind ?? 'vue']);
  protected readonly draft = signal('');
  private readonly log = viewChild.required<ElementRef<HTMLElement>>('log');

  constructor() {
    effect(() => {
      this.agent.messages();
      queueMicrotask(() => this.log().nativeElement.scrollTo({ top: 1e9, behavior: 'smooth' }));
    });
  }

  protected submit(text = this.draft()): void {
    const value = text.trim();
    if (!value) return;
    this.agent.send(value);
    this.draft.set('');
  }

  protected onKey(event: KeyboardEvent): void {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      this.submit();
    }
  }
}
