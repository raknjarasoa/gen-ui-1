import { Injectable, InjectionToken, inject, signal } from '@angular/core';
import { A2uiRendererService } from '@a2ui/angular/v0_9';
import { HttpAgent, type BaseEvent } from '@ag-ui/client';
import { PnlGridState } from '@genui/web-widgets';

export interface ChatMessage {
  role: 'user' | 'assistant' | 'tool' | 'error';
  text: string;
}

/** One protocol event seen by the browser. Observing them is optional (the inspector, in libs/extras). */
export interface ProtocolEvent {
  runId: string;
  channel: 'ag-ui' | 'a2ui' | 'action' | 'error';
  type: string;
  summary: string;
  payload: unknown;
}
export const PROTOCOL_OBSERVER = new InjectionToken<(event: ProtocolEvent) => void>('PROTOCOL_OBSERVER');

/** Browser tools: the agent calls them through AG-UI, the browser executes them once the server accepted the call.
 * Each returns whether it could run. shortcut: the agent never gets the browser's result; declare them in
 * RunAgentInput.tools + resume when it must. */
const BROWSER_TOOLS: Record<string, (grid: PnlGridState) => boolean> = {
  export_csv: (grid) => grid.exportCsv(),
};

/**
 * The AG-UI client. One HttpAgent = one conversation (threadId). Each send() is one run:
 * POST /agui, then a stream of events. A2UI messages arrive in CUSTOM "a2ui" events.
 */
@Injectable({ providedIn: 'root' })
export class AgentService {
  private readonly renderer = inject(A2uiRendererService);
  private readonly observe = inject(PROTOCOL_OBSERVER, { optional: true }) ?? (() => {});
  private readonly grid = inject(PnlGridState);
  private readonly agent = new HttpAgent({ url: '/agui', threadId: crypto.randomUUID() });
  /** Only the latest run may touch the screen: an aborted run can still deliver buffered events. */
  private activeRun = '';

  readonly messages = signal<ChatMessage[]>([]);
  readonly running = signal(false);
  readonly activity = signal('');
  readonly surfaces = signal<string[]>([]);
  /** Last surface touched by the agent, so the page can bring it into view. */
  readonly lastSurface = signal<{ id: string } | null>(null);

  send(text: string): void {
    this.cancelRunning();
    this.messages.update((m) => [...m, { role: 'user', text }]);
    this.agent.addMessage({ id: crypto.randomUUID(), role: 'user', content: text });
    // AG-UI state, read by the orchestrator's code: the selected rows never go into the LLM prompt.
    this.agent.setState({ selection: this.grid.selected().map(({ book, trader }) => ({ book, trader })) });
    void this.run({});
  }

  /** A2UI action (chart click): handled by the orchestrator without the LLM. */
  sendAction(action: { name: string; context: Record<string, unknown> }): void {
    this.cancelRunning();
    this.observe({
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

  private async run(params: { forwardedProps?: object }) {
    const runId = crypto.randomUUID().slice(0, 8);
    const live = () => this.activeRun === runId;
    const toolNames = new Map<string, string>();
    this.activeRun = runId;
    this.running.set(true);
    this.activity.set('L’agent réfléchit…');
    try {
      await this.agent.runAgent(
        { runId, ...params },
        {
          onEvent: ({ event }) =>
            this.observe({ channel: 'ag-ui', type: event.type, runId, summary: summarize(event), payload: event }),
          onToolCallStartEvent: ({ event }) => {
            toolNames.set(event.toolCallId, event.toolCallName);
            if (live()) this.activity.set(`Outil : ${event.toolCallName}…`);
          },
          onToolCallEndEvent: ({ toolCallName }) => {
            if (live()) this.messages.update((m) => [...m, { role: 'tool', text: toolCallName }]);
          },
          onToolCallResultEvent: ({ event }) => {
            const tool = BROWSER_TOOLS[toolNames.get(event.toolCallId) ?? ''];
            if (!tool || !live()) return;
            // The orchestrator returns JSON; on {"erreur"} the agent already tells the user why.
            const result = typeof event.content === 'string' ? (JSON.parse(event.content) as { erreur?: string }) : {};
            if (!result.erreur && !tool(this.grid)) this.fail('Export impossible : aucune grille affichée', runId);
          },
          onCustomEvent: ({ event }) => {
            if (event.name !== 'a2ui' || !live()) return;
            const messages = (event.value as { messages: Record<string, { surfaceId?: string }>[] }).messages;
            for (const m of messages) {
              const kind = Object.keys(m).find((k) => k !== 'version') ?? '?';
              this.observe({ channel: 'a2ui', type: kind, runId, summary: m[kind]?.surfaceId ?? '', payload: m });
            }
            this.renderer.processMessages(messages);
            const created = messages.map(
              (m) => (m as { createSurface?: { surfaceId: string } }).createSurface?.surfaceId,
            );
            this.surfaces.update((s) => [...s, ...created.filter((id): id is string => !!id && !s.includes(id))]);
            const touched = messages.map((m) => Object.values(m).find((v) => typeof v === 'object')?.surfaceId).pop();
            if (touched) this.lastSurface.set({ id: touched });
          },
          onTextMessageEndEvent: ({ textMessageBuffer }) => {
            if (live()) this.messages.update((m) => [...m, { role: 'assistant', text: textMessageBuffer }]);
          },
          onRunErrorEvent: ({ event }) => {
            if (live()) this.fail(event.message, runId);
          },
        },
      );
    } catch (error) {
      if (live() && !(error instanceof DOMException && error.name === 'AbortError')) this.fail(String(error), runId);
    } finally {
      if (live()) {
        this.running.set(false);
        this.activity.set('');
      }
    }
  }

  /** A new question or click cancels the run in progress: the latest one wins, and the chat says so. */
  private cancelRunning(): void {
    if (!this.running()) return;
    this.agent.abortRun();
    this.messages.update((m) => [...m, { role: 'tool', text: 'demande précédente annulée' }]);
  }

  private fail(message: string, runId: string): void {
    this.messages.update((m) => [...m, { role: 'error', text: message }]);
    this.observe({ channel: 'error', type: 'RUN_ERROR', runId, summary: message, payload: message });
  }
}

function summarize(event: BaseEvent): string {
  const e = event as BaseEvent & { toolCallName?: string; delta?: string; name?: string; message?: string };
  return e.toolCallName ?? e.name ?? e.message ?? (e.delta ? e.delta.slice(0, 80) : '');
}
