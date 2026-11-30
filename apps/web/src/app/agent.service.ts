import { Injectable, inject, signal } from '@angular/core';
import { A2uiRendererService } from '@a2ui/angular/v0_9';
import { HttpAgent, type BaseEvent } from '@ag-ui/client';
import { InspectorService } from '@genui/web-inspector';
import { PnlGridState } from '@genui/web-genui';

export interface ChatMessage {
  role: 'user' | 'assistant' | 'tool' | 'error';
  text: string;
}

/** Browser tools: the agent calls them through AG-UI, the browser executes them.
 * shortcut: fire-and-forget, the agent gets no result back; declare them in RunAgentInput.tools + resume when it must. */
const BROWSER_TOOLS: Record<string, (grid: PnlGridState) => void> = {
  export_csv: (grid) => grid.exportCsv(),
};

/**
 * The AG-UI client. One HttpAgent = one conversation (threadId). Each send() is one run:
 * POST /agui, then a stream of events. A2UI messages arrive in CUSTOM "a2ui" events.
 */
@Injectable({ providedIn: 'root' })
export class AgentService {
  private readonly renderer = inject(A2uiRendererService);
  private readonly inspector = inject(InspectorService);
  private readonly grid = inject(PnlGridState);
  private readonly agent = new HttpAgent({ url: '/agui', threadId: crypto.randomUUID() });

  readonly messages = signal<ChatMessage[]>([]);
  readonly running = signal(false);
  readonly activity = signal('');
  readonly surfaces = signal<string[]>([]);
  /** Last surface touched by the agent, so the page can bring it into view. */
  readonly lastSurface = signal<{ id: string } | null>(null);

  send(text: string): void {
    this.messages.update((m) => [...m, { role: 'user', text }]);
    this.agent.addMessage({ id: crypto.randomUUID(), role: 'user', content: text });
    const selected = this.grid.selected().map(({ book, trader }) => ({ book, trader }));
    const context = selected.length ? [{ description: 'Lignes sélectionnées', value: JSON.stringify(selected) }] : [];
    void this.run({ context });
  }

  /** A2UI action (chart click): handled by the orchestrator without the LLM. */
  sendAction(action: { name: string; context: Record<string, unknown> }): void {
    this.inspector.record({
      channel: 'action',
      type: action.name,
      runId: '',
      summary: JSON.stringify(action.context),
      payload: action,
    });
    const detail = Object.values(action.context).join(' = ');
    this.messages.update((m) => [...m, { role: 'tool', text: `action ${action.name} : ${detail} (sans LLM)` }]);
    void this.run({ forwardedProps: { a2uiAction: action } });
  }

  private async run(params: { context?: { description: string; value: string }[]; forwardedProps?: object }) {
    if (this.running()) this.agent.abortRun(); // a new action cancels the previous run: the latest one wins
    const runId = crypto.randomUUID().slice(0, 8);
    this.running.set(true);
    this.activity.set('L’agent réfléchit…');
    try {
      await this.agent.runAgent(
        { runId, ...params },
        {
          onEvent: ({ event }) =>
            this.inspector.record({
              channel: 'ag-ui',
              type: event.type,
              runId,
              summary: summarize(event),
              payload: event,
            }),
          onToolCallStartEvent: ({ event }) => this.activity.set(`Outil : ${event.toolCallName}…`),
          onToolCallEndEvent: ({ toolCallName }) => {
            this.messages.update((m) => [...m, { role: 'tool', text: toolCallName }]);
            BROWSER_TOOLS[toolCallName]?.(this.grid);
          },
          onCustomEvent: ({ event }) => {
            if (event.name !== 'a2ui') return;
            const messages = (event.value as { messages: Record<string, { surfaceId?: string }>[] }).messages;
            for (const m of messages) {
              const kind = Object.keys(m).find((k) => k !== 'version') ?? '?';
              this.inspector.record({
                channel: 'a2ui',
                type: kind,
                runId,
                summary: m[kind]?.surfaceId ?? '',
                payload: m,
              });
            }
            this.renderer.processMessages(messages);
            const created = messages.map(
              (m) => (m as { createSurface?: { surfaceId: string } }).createSurface?.surfaceId,
            );
            this.surfaces.update((s) => [...s, ...created.filter((id): id is string => !!id && !s.includes(id))]);
            const touched = messages.map((m) => Object.values(m).find((v) => typeof v === 'object')?.surfaceId).pop();
            if (touched) this.lastSurface.set({ id: touched });
          },
          onTextMessageEndEvent: ({ textMessageBuffer }) =>
            this.messages.update((m) => [...m, { role: 'assistant', text: textMessageBuffer }]),
          onRunErrorEvent: ({ event }) => this.fail(event.message, runId),
        },
      );
    } catch (error) {
      if (!(error instanceof DOMException && error.name === 'AbortError')) this.fail(String(error), runId);
    } finally {
      this.running.set(false);
      this.activity.set('');
    }
  }

  private fail(message: string, runId: string): void {
    this.messages.update((m) => [...m, { role: 'error', text: message }]);
    this.inspector.record({ channel: 'error', type: 'RUN_ERROR', runId, summary: message, payload: message });
  }
}

function summarize(event: BaseEvent): string {
  const e = event as BaseEvent & { toolCallName?: string; delta?: string; name?: string; message?: string };
  return e.toolCallName ?? e.name ?? e.message ?? (e.delta ? e.delta.slice(0, 80) : '');
}
