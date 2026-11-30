import { ChangeDetectionStrategy, Component, ElementRef, afterRenderEffect, inject, signal } from '@angular/core';
import { SurfaceComponent } from '@a2ui/angular/v0_9';
import { InspectorPanelComponent, InspectorService } from '@genui/web-inspector';
import { AgentService } from './agent.service';
import { Chat } from './chat';

interface Health {
  llm_mode: string;
  dataset: string;
}

@Component({
  selector: 'app-root',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Chat, SurfaceComponent, InspectorPanelComponent],
  templateUrl: './app.html',
  styleUrl: './app.css',
})
export class App {
  protected readonly agent = inject(AgentService);
  protected readonly inspector = inject(InspectorService);
  protected readonly inspectorOpen = signal(false);
  protected readonly health = signal<Health | null>(null);

  constructor() {
    const host = inject(ElementRef<HTMLElement>);
    afterRenderEffect(() => {
      const last = this.agent.lastSurface();
      if (last)
        host.nativeElement
          .querySelector(`[data-surface="${last.id}"]`)
          ?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
    fetch('/health')
      .then((r) => r.json())
      .then((h: Health) => this.health.set(h))
      .catch(() => this.health.set(null));
  }
}
