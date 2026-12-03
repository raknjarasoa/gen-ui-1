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
});
