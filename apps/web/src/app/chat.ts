import { ChangeDetectionStrategy, Component, ElementRef, effect, inject, signal, viewChild } from '@angular/core';
import { PnlGridState } from '@genui/web-widgets';
import { AgentService } from './agent.service';

const SUGGESTIONS = [
  'PnL d’hier par desk',
  'Groupe par trader et ajoute le MTD',
  'Tableau seul',
  'Ajoute un graphique',
  'Pourquoi EQD-PAR-03 perd 2 M ?',
  'Exporte en CSV',
];

@Component({
  selector: 'app-chat',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './chat.html',
  styleUrl: './chat.css',
})
export class Chat {
  protected readonly agent = inject(AgentService);
  protected readonly grid = inject(PnlGridState);
  protected readonly suggestions = SUGGESTIONS;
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
