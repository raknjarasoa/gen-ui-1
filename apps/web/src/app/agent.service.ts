import { Injectable, InjectionToken, inject, signal } from '@angular/core';
import { HttpAgent, type BaseEvent } from '@ag-ui/client';
import { LayoutStore } from './layout.store';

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

/**
 * The AG-UI client. One HttpAgent = one conversation (threadId). Each send() is one run:
 * POST /agui, then a stream of events. shortcut: until step 5 of plan v5 the chat only shows text and tool names.
 */
@Injectable({ providedIn: 'root' })
export class AgentService {
  private readonly observe = inject(PROTOCOL_OBSERVER, { optional: true }) ?? (() => {});
  private readonly store = inject(LayoutStore);
  private readonly agent = new HttpAgent({ url: '/agui', threadId: crypto.randomUUID() });
  /** Only the latest run may touch the screen: an aborted run can still deliver buffered events. */
  private activeRun = '';

  readonly messages = signal<ChatMessage[]>([]);
  readonly running = signal(false);
  readonly activity = signal('');

  send(text: string): void {
    this.cancelRunning();
    this.messages.update((m) => [...m, { role: 'user', text }]);
    this.agent.addMessage({ id: crypto.randomUUID(), role: 'user', content: text });
    // AG-UI state, read by the orchestrator's code: the selected rows never go into the LLM prompt.
    this.agent.setState({ selection: this.store.selection() });
    void this.run({});
  }

  private async run(params: object) {
    const runId = crypto.randomUUID().slice(0, 8);
    const live = () => this.activeRun === runId;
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
            if (live()) this.activity.set(`Outil : ${event.toolCallName}…`);
          },
          onToolCallEndEvent: ({ toolCallName }) => {
            if (live()) this.messages.update((m) => [...m, { role: 'tool', text: toolCallName }]);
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

  /** A new question cancels the run in progress: the latest one wins, and the chat says so. */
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
