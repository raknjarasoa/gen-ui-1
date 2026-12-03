import { expect, test, type Page } from '@playwright/test';

/** The app alone, no agent: every change goes through the LayoutStore. Fixture dataset: Equity Cash = 195 EUR. */
const widget = (page: Page, title: string | RegExp) =>
  page.locator('app-widget', { has: page.getByRole('heading', { name: title }) });
const state = (page: Page) => page.getByTestId('layout-state');

test('Vue : bascule, drill, enregistrer puis revenir', async ({ page }) => {
  await page.goto('/');
  await expect(page).toHaveURL(/\/vue\/pnl-desk$/);
  const w = widget(page, 'PnL jour par desk');
  await expect(w.locator('.ag-row', { hasText: 'Total' })).toContainText(/195\s€/);
  await expect(w.locator('.missing')).toContainText('1 ligne(s) sans cours'); // Erin: no close, not interpolated

  await w.getByRole('button', { name: 'Graphique' }).click();
  await expect(state(page)).toHaveText('Non enregistré');
  await w.locator('.highcharts-point').first().click(); // drill into Equity Cash: by book, no server of agents
  const drilled = widget(page, 'PnL jour par book · Equity Cash');
  await expect(drilled.locator('.highcharts-point')).toHaveCount(3);

  await page.getByRole('button', { name: 'Enregistrer', exact: true }).click();
  await page.getByLabel('Nom de la version').fill('clôture');
  await page.getByRole('button', { name: 'Enregistrer la version' }).click();
  await expect(state(page)).toHaveText('Version 2');

  await page.getByLabel('Version du layout').selectOption({ label: 'v1 · initiale' });
  await expect(widget(page, 'PnL jour par desk').locator('.ag-row', { hasText: 'Total' })).toContainText(/195\s€/);
  await expect(state(page)).toHaveText('Version 1');

  // Going back is saved as the latest version, which the next visit opens (and the other tests expect).
  await page.getByRole('button', { name: 'Enregistrer', exact: true }).click();
  await page.getByLabel('Nom de la version').fill('retour à l’initiale');
  await page.getByRole('button', { name: 'Enregistrer la version' }).click();
  await expect(state(page)).toHaveText('Version 3');
});

test('Cockpit : bibliothèque, wizard de création puis de modification, retrait', async ({ page }) => {
  await page.goto('/cockpit/eqd');
  await expect(page.locator('app-widget')).toHaveCount(10);

  await page.getByRole('button', { name: 'Bibliothèque', exact: true }).click();
  await page.getByRole('button', { name: 'Ajouter PnL YTD par desk' }).click();
  await expect(page.locator('app-widget').last().getByRole('heading')).toHaveText('PnL YTD par desk');

  await page.getByRole('button', { name: 'Créer un widget' }).click();
  const dialog = page.getByRole('dialog');
  const chip = (name: string) => dialog.locator('label.chip').filter({ hasText: new RegExp(`^\\s*${name}\\s*$`) });
  await dialog.getByText('Table', { exact: true }).click();
  await page.getByRole('button', { name: 'Suivant' }).click();
  await chip('Desk').click(); // un-group by desk...
  await chip('Book').click(); // ...group by book
  await chip('Equity Cash').click();
  await page.getByRole('button', { name: 'Suivant' }).click();
  await page.getByRole('button', { name: 'Créer le widget' }).click();
  const created = widget(page, 'PnL jour par book · Equity Cash');
  await expect(created.locator('.ag-row', { hasText: 'Total' })).toContainText(/195\s€/);

  await created.getByRole('button', { name: 'Modifier' }).click(); // reopens pre-filled
  await page.getByRole('button', { name: 'Suivant' }).click();
  await expect(dialog.getByRole('checkbox', { name: 'Book' })).toBeChecked();
  await chip('Book').click();
  await chip('Trader').click();
  await page.getByRole('button', { name: 'Suivant' }).click();
  await page.getByRole('button', { name: 'Appliquer' }).click();
  await expect(widget(page, 'PnL jour par trader · Equity Cash')).toBeVisible();

  await page.getByRole('button', { name: 'Retirer PnL MTD par desk' }).click();
  await expect(page.locator('app-widget')).toHaveCount(11);
});

test('Cockpit stress : 200 widgets, chacun ne charge ses lignes qu’à l’affichage', async ({ page }) => {
  let computes = 0;
  page.on('request', (r) => r.url().endsWith('/api/compute') && computes++);
  await page.goto('/cockpit/stress');
  await expect(page.locator('app-widget')).toHaveCount(200);
  await expect(page.locator('app-widget').first().locator('.highcharts-point').first()).toBeVisible();
  expect(computes).toBeLessThan(30); // only the widgets near the viewport

  const last = page.locator('app-widget').last();
  await last.scrollIntoViewIfNeeded();
  await expect(last.locator('.foot')).toContainText('Séance du 27/11/2026');
});
