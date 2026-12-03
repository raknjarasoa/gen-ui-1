/** The shell: the app's pages on the left (router), the chat on the right, the protocol inspector on demand. */
import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { InspectorPanelComponent, InspectorService } from '@genui/web-inspector';
import { api } from './api';
import { Chat } from './chat';
import type { PageInfo } from './layout.store';

interface Health {
  llm_mode: string;
  dataset: string;
}

@Component({
  selector: 'app-root',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Chat, InspectorPanelComponent, RouterLink, RouterLinkActive, RouterOutlet],
  templateUrl: './app.html',
  styleUrl: './app.css',
})
export class App {
  protected readonly inspector = inject(InspectorService);
  protected readonly inspectorOpen = signal(false);
  protected readonly health = signal<Health | null>(null);
  protected readonly pages = signal<PageInfo[]>([]);

  constructor() {
    api<PageInfo[]>('/layouts').then((pages) => this.pages.set(pages));
    fetch('/health')
      .then((r) => r.json())
      .then((h: Health) => this.health.set(h))
      .catch(() => this.health.set(null));
  }
}
