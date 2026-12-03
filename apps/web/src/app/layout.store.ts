/**
 * The page's state (a Vue or a Cockpit) and the ONLY way to change it: a click, the wizard, a drill and the agent
 * all go through here. Read by page, widget, wizard and library components; agent.service.ts sends its projection
 * (an AgentState) and hands it the agent's STATE_DELTA events. app-api keeps the saved layout versions.
 */
import { Injectable, signal } from '@angular/core';
import {
  configFromWizard,
  keepTitle,
  wizardFromConfig,
  type AgentState,
  type Explain,
  type Line,
  type WidgetConfig,
  type WidgetState,
  type WizardModel,
} from '@genui/web-widgets';
import { applyPatch, type Operation } from 'fast-json-patch';
import { api } from './api';

export interface Version {
  version: number;
  name: string;
  savedAt: string;
}
export interface PageInfo {
  id: string;
  kind: 'vue' | 'cockpit';
  title: string;
  versions: Version[];
}
/** rev = the store-wide number of the last manual change to this widget: an agent delta tests it. */
export interface Widget {
  config: WidgetConfig;
  rev: number;
}
export interface Draft {
  page: PageInfo;
  version: number; // the saved version this draft started from
  widgets: Record<string, Widget>;
  order: string[];
  dirty: boolean;
}
/** What "Annuler l'action de l'agent" restores: each widget the last run touched, as it was (null: absent). */
export interface AgentUndo {
  page: string;
  order: string[];
  widgets: Record<string, Widget | null>;
}

/** A widget as the agent sees it. */
function widgetState({ config, rev }: Widget): WidgetState {
  return {
    rev,
    display: config.visual.display,
    wizard: wizardFromConfig(config),
    presentation: config.visual.presentation,
  };
}

@Injectable({ providedIn: 'root' })
export class LayoutStore {
  readonly draft = signal<Draft | null>(null);
  /** Lines selected in a grid: sent to the agent's code (explain_selection), never shown to the LLM. */
  readonly selection = signal<Line[]>([]);
  /** The wizard to show: a widget to modify (id), or a pre-filled model (from the agent). */
  readonly wizard = signal<{ id?: string; model?: WizardModel } | null>(null);
  /** PnL explain factors written by the agent, drawn as a waterfall. */
  readonly explain = signal<Explain | null>(null);
  /** Widgets the user edited while the agent was changing them: left as they are, and told to the agent. */
  readonly conflicts = signal<string[]>([]);
  readonly agentUndo = signal<AgentUndo | null>(null);
  /** The CSV export of each grid on screen: the agent's export_csv runs the same code as the button. */
  readonly exporters = new Map<string, () => void>();
  /** Drafts of the pages visited in this session: navigating away keeps unsaved changes, a reload loses them. */
  private readonly drafts = new Map<string, Draft>();
  // Only grows, and every manual change takes a new number: a delta prepared before it fails its `test rev`.
  private lastRev = 0;

  async open(id: string): Promise<void> {
    this.set(this.drafts.get(id) ?? (await this.load(id)));
  }

  /** A manual edit (switch, drill, wizard): new rev, so the user wins over an agent run in progress. */
  edit(id: string, config: WidgetConfig): void {
    this.change((d) => ({ ...d, widgets: { ...d.widgets, [id]: { config, rev: ++this.lastRev } } }));
  }

  add(config: Omit<WidgetConfig, 'id'>): string {
    const ids = Object.keys(this.draft()?.widgets ?? {}).map((id) => Number(id.slice(2)) || 0);
    const id = `w-${Math.max(0, ...ids) + 1}`;
    const widget = { config: { ...config, id }, rev: ++this.lastRev };
    this.change((d) => ({ ...d, widgets: { ...d.widgets, [id]: widget }, order: [...d.order, id] }));
    return id;
  }

  remove(id: string): void {
    this.change((d) => {
      const { [id]: _, ...widgets } = d.widgets;
      return { ...d, widgets, order: d.order.filter((w) => w !== id) };
    });
  }

  /** "Enregistrer": a new layout version in app-api. The button and the agent's save_layout both call this. */
  async save(name: string): Promise<number> {
    const d = this.draft()!;
    const widgets = d.order.map((id) => d.widgets[id].config);
    const { version } = await api<{ version: number }>(`/layouts/${d.page.id}/versions`, {
      name,
      widgets,
      order: d.order,
    });
    this.set({ ...d, page: await api<PageInfo>(`/layouts/${d.page.id}`), version, dirty: false });
    return version;
  }

  /** Back to a saved version: the draft is replaced, unsaved changes are dropped. */
  async revert(version: number): Promise<void> {
    this.set(await this.load(this.draft()!.page.id, version));
  }

  /** The AgentState sent with a new message. A new run forgets the previous one's undo and conflicts. */
  startAgentRun(): AgentState {
    const d = this.draft()!;
    const widgets = Object.fromEntries(Object.entries(d.widgets).map(([id, w]) => [id, widgetState(w)]));
    const page = { kind: d.page.kind, id: d.page.id, version: d.version, dirty: d.dirty };
    const state = { page, widgets, order: d.order, selection: this.selection(), conflicts: this.conflicts() };
    this.conflicts.set([]);
    this.agentUndo.set(null);
    return { ...state, explain: this.explain() };
  }

  /** One STATE_DELTA from the agent. A failed `test rev` means the user edited that widget meanwhile: the user
   * wins, the delta is dropped and the widget noted in `conflicts`. Agent changes keep rev: they are not manual. */
  applyAgent(delta: Operation[], pageId: string): boolean {
    const d = this.draft();
    if (d?.page.id !== pageId) return false; // the user left the page during the run
    const before = Object.fromEntries(Object.entries(d.widgets).map(([id, w]) => [id, widgetState(w)]));
    let after: { widgets: Record<string, WidgetState>; order: string[]; explain?: Explain | null };
    try {
      after = applyPatch({ widgets: before, order: d.order, explain: this.explain() }, delta, false, false).newDocument;
    } catch {
      this.conflicts.update((c) => [...c, delta[0].path.split('/')[2]]);
      return false;
    }
    this.explain.set(after.explain ?? null);
    const undo = this.agentUndo() ?? { page: pageId, order: d.order, widgets: {} };
    const widgets: Record<string, Widget> = {};
    for (const id of new Set([...Object.keys(before), ...Object.keys(after.widgets)])) {
      const [old, next] = [d.widgets[id], after.widgets[id]];
      if (old && next && JSON.stringify(before[id]) === JSON.stringify(next)) widgets[id] = old;
      else if (!(id in undo.widgets)) undo.widgets[id] = old ?? null;
      if (!next || widgets[id]) continue;
      const wizard = old ? keepTitle(wizardFromConfig(old.config), next.wizard) : next.wizard;
      widgets[id] = { config: { id, ...configFromWizard(wizard, next.presentation, next.display) }, rev: next.rev };
    }
    if (Object.keys(undo.widgets).length) {
      this.agentUndo.set({ ...undo });
      this.set({ ...d, widgets, order: after.order, dirty: true });
    }
    return true;
  }

  /** "Annuler l'action de l'agent": every widget the last run touched comes back at once, a manual change. */
  undoAgent(): void {
    const undo = this.agentUndo();
    const d = this.draft();
    if (!undo || d?.page.id !== undo.page) return;
    const widgets = { ...d.widgets };
    for (const [id, old] of Object.entries(undo.widgets)) {
      if (old) widgets[id] = { config: old.config, rev: ++this.lastRev };
      else delete widgets[id];
    }
    const kept = undo.order.filter((id) => id in widgets); // widgets added by hand since then stay, at the end
    const order = [...kept, ...d.order.filter((id) => id in widgets && !kept.includes(id))];
    this.agentUndo.set(null);
    this.set({ ...d, widgets, order, dirty: true });
  }

  private async load(id: string, version?: number): Promise<Draft> {
    const page = await api<PageInfo>(`/layouts/${id}`);
    const n = version ?? page.versions.at(-1)!.version;
    const saved = await api<{ widgets: WidgetConfig[]; order: string[] }>(`/layouts/${id}/versions/${n}`);
    const widgets = Object.fromEntries(saved.widgets.map((c) => [c.id, { config: c, rev: ++this.lastRev }]));
    return { page, version: n, widgets, order: saved.order, dirty: false };
  }

  private change(fn: (draft: Draft) => Draft): void {
    const draft = this.draft();
    if (draft) this.set({ ...fn(draft), dirty: true });
  }

  private set(draft: Draft): void {
    if (draft.page.id !== this.draft()?.page.id) this.selection.set([]); // a selection belongs to its page
    this.drafts.set(draft.page.id, draft);
    this.draft.set(draft);
  }
}
