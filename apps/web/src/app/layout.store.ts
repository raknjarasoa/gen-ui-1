/**
 * The page's state (a Vue or a Cockpit) and the ONLY way to change it: a click, the wizard, a drill and the agent
 * all go through here. Read by page, widget, wizard and library components; projected for the agent by
 * agent.service.ts. Unsaved changes live in this browser session; app-api keeps the saved layout versions.
 */
import { Injectable, signal } from '@angular/core';
import type { Line, WidgetConfig, WizardModel } from '@genui/web-widgets';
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

@Injectable({ providedIn: 'root' })
export class LayoutStore {
  readonly draft = signal<Draft | null>(null);
  /** Lines selected in a grid: sent to the agent's code (explain_selection), never shown to the LLM. */
  readonly selection = signal<Line[]>([]);
  /** The wizard to show: a widget to modify (id), or a pre-filled model (from the agent). */
  readonly wizard = signal<{ id?: string; model?: WizardModel } | null>(null);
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
