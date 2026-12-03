import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { WidgetConfig } from '@genui/web-widgets';
import { LayoutStore } from './layout.store';

const widget = (id: string, title = id): WidgetConfig => ({
  id,
  title,
  visual: { type: 'chart', display: 'chart', chartType: 'column', presentation: {} },
  gridConfig: { datasource: 'pnl', measures: ['pnl_daily'], groupBy: ['desk'], filters: {}, asOf: null },
});

/** A fake app-api: two saved versions of the "eqd" cockpit, and the version POSTs it receives. */
function fakeApi() {
  const versions = [
    { name: 'initiale', widgets: [widget('w-1'), widget('w-2')], order: ['w-1', 'w-2'] },
    { name: 'clôture', widgets: [widget('w-1', 'Renommé')], order: ['w-1'] },
  ];
  const page = () => ({
    id: 'eqd',
    kind: 'cockpit',
    title: 'Cockpit',
    versions: versions.map((v, i) => ({ version: i + 1, name: v.name, savedAt: '' })),
  });
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const n = Number(url.split('/versions/')[1]);
      let body: unknown = page();
      if (init?.method === 'POST') body = { version: versions.push(JSON.parse(String(init.body))) };
      else if (n) body = versions[n - 1];
      return new Response(JSON.stringify(body));
    }),
  );
  return versions;
}

describe('LayoutStore', () => {
  let store: LayoutStore;
  let versions: ReturnType<typeof fakeApi>;
  beforeEach(async () => {
    versions = fakeApi();
    store = new LayoutStore();
    await store.open('eqd');
  });
  const draft = () => store.draft()!;

  it('opens the latest saved version, clean', () => {
    expect(draft().version).toBe(2);
    expect(draft().order).toEqual(['w-1']);
    expect(draft().dirty).toBe(false);
  });

  it('gives a manual edit a new rev and marks the page unsaved', () => {
    const before = draft().widgets['w-1'].rev;
    store.edit('w-1', widget('w-1', 'Édité'));
    expect(draft().widgets['w-1'].rev).toBeGreaterThan(before);
    expect(draft().widgets['w-1'].config.title).toBe('Édité');
    expect(draft().dirty).toBe(true);
  });

  it('adds with a fresh id at the end, and removes from widgets and order', () => {
    const id = store.add(widget('ignored'));
    expect(id).toBe('w-2');
    expect(draft().order).toEqual(['w-1', 'w-2']);
    store.remove('w-1');
    expect(draft().order).toEqual(['w-2']);
    expect(Object.keys(draft().widgets)).toEqual(['w-2']);
  });

  it('saves a new version and goes back to an older one', async () => {
    store.add(widget('x'));
    expect(await store.save('fin de journée')).toBe(3);
    expect(versions[2]).toMatchObject({ name: 'fin de journée', order: ['w-1', 'w-2'] });
    expect(draft()).toMatchObject({ version: 3, dirty: false });

    const rev = draft().widgets['w-1'].rev;
    await store.revert(1);
    expect(draft()).toMatchObject({ version: 1, order: ['w-1', 'w-2'], dirty: false });
    expect(draft().widgets['w-1'].rev).toBeGreaterThan(rev); // a reverted widget refuses older agent deltas
  });

  it('keeps unsaved changes when the user comes back to a page in the same session', async () => {
    store.edit('w-1', widget('w-1', 'Brouillon'));
    await store.open('eqd');
    expect(draft().widgets['w-1'].config.title).toBe('Brouillon');
  });

  describe('agent deltas', () => {
    const test = (id: string, rev: number) => ({ op: 'test' as const, path: `/widgets/${id}/rev`, value: rev });
    const rev = (id: string) => draft().widgets[id].rev;

    it('sends the page as an AgentState, then forgets the previous run', () => {
      store.selection.set([{ book: 'B1', trader: 'T1' }]);
      const state = store.startAgentRun();
      expect(state.page).toEqual({ kind: 'cockpit', id: 'eqd', version: 2, dirty: false });
      expect(state.widgets['w-1']).toMatchObject({ rev: rev('w-1'), display: 'chart', wizard: { groupBy: ['desk'] } });
      expect(state.selection).toEqual([{ book: 'B1', trader: 'T1' }]);
    });

    it('applies a tested delta through the wizard, without a new rev, and keeps a derived title derived', () => {
      const before = rev('w-1');
      store.edit('w-1', { ...widget('w-1', 'PnL jour par desk') });
      const r = rev('w-1');
      const ok = store.applyAgent(
        [test('w-1', r), { op: 'replace', path: '/widgets/w-1/wizard/groupBy/0', value: 'trader' }],
        'eqd',
      );
      expect(ok).toBe(true);
      expect(draft().widgets['w-1']).toMatchObject({ rev: r, config: { title: 'PnL jour par trader' } });
      expect(draft().widgets['w-1'].config.gridConfig.groupBy).toEqual(['trader']);
      expect(r).toBeGreaterThan(before);
    });

    it('lets the user win: a delta on an edited widget is dropped and noted as a conflict', () => {
      const r = rev('w-1');
      store.edit('w-1', widget('w-1', 'À la main'));
      expect(
        store.applyAgent([test('w-1', r), { op: 'replace', path: '/widgets/w-1/display', value: 'grid' }], 'eqd'),
      ).toBe(false);
      expect(draft().widgets['w-1'].config).toMatchObject({ title: 'À la main', visual: { display: 'chart' } });
      expect(store.conflicts()).toEqual(['w-1']);
      expect(store.startAgentRun().conflicts).toEqual(['w-1']); // told to the agent once...
      expect(store.conflicts()).toEqual([]); // ...then forgotten
    });

    it('adds and removes, then "Annuler" restores everything the run touched at once', async () => {
      store.add(widget('x')); // w-2, by hand
      store.startAgentRun();
      const added = {
        rev: 0,
        display: 'grid',
        wizard: { type: 'table', datasource: 'pnl', measures: ['pnl_ytd'], groupBy: ['book'], filters: {} },
        presentation: {},
      };
      store.applyAgent(
        [
          { op: 'add', path: '/widgets/w-a1', value: added },
          { op: 'add', path: '/order/-', value: 'w-a1' },
        ],
        'eqd',
      );
      store.applyAgent(
        [
          test('w-1', rev('w-1')),
          { op: 'test', path: '/order/0', value: 'w-1' },
          { op: 'remove', path: '/widgets/w-1' },
          { op: 'remove', path: '/order/0' },
        ],
        'eqd',
      );
      expect(draft().order).toEqual(['w-2', 'w-a1']);
      expect(draft().widgets['w-a1'].config).toMatchObject({ title: 'PnL YTD par book', visual: { display: 'grid' } });

      store.undoAgent();
      expect(draft().order).toEqual(['w-1', 'w-2']);
      expect(Object.keys(draft().widgets).sort()).toEqual(['w-1', 'w-2']);
      expect(store.agentUndo()).toBeNull();
    });

    it('ignores the deltas of a run started on another page', () => {
      expect(store.applyAgent([{ op: 'replace', path: '/widgets/w-1/display', value: 'grid' }], 'pnl-desk')).toBe(
        false,
      );
      expect(store.conflicts()).toEqual([]);
    });

    it('draws the explain the agent wrote, without touching the widgets', () => {
      const explain = { title: 'PnL explain', total: 10, factors: [{ factor: 'delta', label: 'Delta', pnl: 10 }] };
      store.applyAgent([{ op: 'add', path: '/explain', value: explain }], 'eqd');
      expect(store.explain()).toEqual(explain);
      expect(draft().dirty).toBe(false);
    });
  });
});
