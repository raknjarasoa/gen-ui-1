/**
 * The AG-UI client, browser side. One HttpAgent = one conversation (threadId); each send() is one run:
 * POST /agui with the message and the AgentState projected from the LayoutStore, then a stream of events.
 * STATE_DELTA -> store.applyAgent. C tools (open_page, open_widget_wizard, save_layout, export_csv) run here.
 */
import { Injectable, InjectionToken, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import { EventType, HttpAgent, type BaseEvent } from '@ag-ui/client';
import type { WizardModel } from '@genui/web-widgets';
import { LayoutStore } from './layout.store';

export interface ChatMessage {
  role: 'user' | 'assistant' | 'tool' | 'error';
  text: string;
}

/** One protocol event seen by the browser. Observing them is optional (the inspector, in libs/extras). */
export interface ProtocolEvent {
  runId: string;
  channel: 'ag-ui' | 'state' | 'action' | 'error';
  type: string;
  summary: string;
  payload: unknown;
}
export const PROTOCOL_OBSERVER = new InjectionToken<(event: ProtocolEvent) => void>('PROTOCOL_OBSERVER');

interface ToolArgs {
  kind?: string;
  id?: string;
  name?: string;
  wizard?: Partial<WizardModel>;
}

@Injectable({ providedIn: 'root' })
export class AgentService {
  private readonly observe = inject(PROTOCOL_OBSERVER, { optional: true }) ?? (() => {});
  private readonly store = inject(LayoutStore);
  private readonly router = inject(Router);
  private readonly agent = new HttpAgent({ url: '/agui', threadId: crypto.randomUUID() });
  /** Only the latest run may touch the page: an aborted run can still deliver buffered events. */
  private activeRun = '';

  readonly messages = signal<ChatMessage[]>([]);
  readonly running = signal(false);
  readonly activity = signal('');

  send(text: string): void {
    this.cancelRunning();
    this.messages.update((m) => [...m, { role: 'user', text }]);
    this.agent.addMessage({ id: crypto.randomUUID(), role: 'user', content: text });
    // AG-UI state, the agent's whole view of the page. Its code reads the selection; the LLM only counts it.
    this.agent.setState(this.store.startAgentRun());
    void this.run();
  }

  private async run() {
    const runId = crypto.randomUUID().slice(0, 8);
    const page = this.store.draft()?.page.id ?? '';
    const live = () => this.activeRun === runId;
    const calls = new Map<string, { name: string; args: ToolArgs }>();
    this.activeRun = runId;
    this.running.set(true);
    this.activity.set('L’agent réfléchit…');
    try {
      await this.agent.runAgent(
        { runId },
        {
          onEvent: ({ event }) => {
            if (event.type === EventType.STATE_DELTA) return; // shown on the "state" channel, once applied
            this.observe({ channel: 'ag-ui', type: event.type, runId, summary: summarize(event), payload: event });
          },
          onToolCallStartEvent: ({ event }) => {
            if (live()) this.activity.set(`Outil : ${event.toolCallName}…`);
          },
          onToolCallEndEvent: ({ event, toolCallName, toolCallArgs }) => {
            calls.set(event.toolCallId, { name: toolCallName, args: toolCallArgs });
            if (live()) this.say('tool', toolCallName);
          },
          // A C tool runs once the server accepted it: a refusal ({"erreur"}) is explained by the agent instead.
          onToolCallResultEvent: ({ event }) => {
            const call = calls.get(event.toolCallId);
            const result = typeof event.content === 'string' ? (JSON.parse(event.content) as { erreur?: string }) : {};
            if (call && live() && !result.erreur) {
              void this.browserTool(call.name, call.args, runId);
            }
          },
          // The store is the state: the client's own copy is not used, so stop it there (and its warning).
          onStateDeltaEvent: ({ event }) => {
            if (live()) {
              const applied = this.store.applyAgent(event.delta, page);
              const widget = String(event.delta[0]?.path ?? '').split('/')[2] ?? '';
              const summary = `${widget} ${applied ? 'appliqué' : 'refusé : modifié à la main'}`;
              this.observe({ channel: 'state', type: 'STATE_DELTA', runId, summary, payload: event.delta });
              if (!applied) this.say('tool', `${widget} modifié à la main pendant le run : laissé tel quel`);
            }
            return { stopPropagation: true };
          },
          onTextMessageEndEvent: ({ textMessageBuffer }) => {
            if (live()) this.say('assistant', textMessageBuffer);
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

  /** The C tools: what only the browser can do. Each one runs the same code as the app's own button. */
  private async browserTool(name: string, args: ToolArgs, runId: string): Promise<void> {
    try {
      if (name === 'open_page') await this.router.navigate(['/', args.kind, args.id]);
      else if (name === 'save_layout') await this.store.save(args.name ?? '');
      else if (name === 'open_widget_wizard') {
        const model = args.wizard && ({ datasource: 'pnl', filters: {}, ...args.wizard } as WizardModel);
        this.store.wizard.set({ id: args.id, model });
      } else if (name === 'export_csv') {
        const exportCsv = this.store.exporters.get(args.id ?? '');
        if (!exportCsv) throw new Error(`Export impossible : ${args.id} n’est pas affiché en grille`);
        exportCsv();
      } else return;
      this.observe({ channel: 'action', type: name, runId, summary: JSON.stringify(args), payload: args });
    } catch (error) {
      this.fail(error instanceof Error ? error.message : String(error), runId);
    }
  }

  /** A new question cancels the run in progress: the latest one wins, and the chat says so. */
  private cancelRunning(): void {
    if (!this.running()) return;
    this.agent.abortRun();
    this.say('tool', 'demande précédente annulée');
  }

  private say(role: ChatMessage['role'], text: string): void {
    this.messages.update((m) => [...m, { role, text }]);
  }

  private fail(message: string, runId: string): void {
    this.say('error', message);
    this.observe({ channel: 'error', type: 'RUN_ERROR', runId, summary: message, payload: message });
  }
}

function summarize(event: BaseEvent): string {
  const e = event as BaseEvent & { toolCallName?: string; delta?: string; name?: string; message?: string };
  return e.toolCallName ?? e.name ?? e.message ?? (typeof e.delta === 'string' ? e.delta.slice(0, 80) : '');
}
