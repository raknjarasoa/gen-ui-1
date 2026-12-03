import { expect, test, type Page } from '@playwright/test';

/** The chat scenarios of docs/plan-v5.html (section 1), LLM in replay, on the fixture (Equity Cash = 195 EUR). */
async function ask(page: Page, question: string) {
  await page.getByLabel('Votre question').fill(question);
  await page.keyboard.press('Enter');
  await expect(page.getByRole('status')).toHaveCount(0); // the run is over
}
const widget = (page: Page, title: string) =>
  page.locator('app-widget', { has: page.getByRole('heading', { name: title, exact: true }) });
const undo = (page: Page) => page.getByRole('button', { name: 'Annuler l’action de l’agent' });

test('Vue : « passe en graphique, par trader », puis annuler en un clic', async ({ page }) => {
  await page.goto('/vue/pnl-desk');
  await expect(widget(page, 'PnL jour par desk').locator('.ag-row', { hasText: 'Total' })).toBeVisible();
  await ask(page, 'passe en graphique, par trader');
  const byTrader = widget(page, 'PnL jour par trader');
  await expect(byTrader.locator('.highcharts-point')).toHaveCount(5); // Erin has no close: no bar
  await expect(page.getByTestId('layout-state')).toHaveText('Non enregistré');

  await undo(page).click();
  await expect(widget(page, 'PnL jour par desk').locator('.ag-row', { hasText: 'Total' })).toContainText(/195\s€/);
  await expect(undo(page)).toHaveCount(0);
});

test('conflit : une modification à la main pendant le run gagne, et l’agent l’apprend', async ({ page }) => {
  await page.goto('/vue/pnl-desk');
  const w = page.locator('app-widget');
  await expect(w.locator('.ag-row', { hasText: 'Total' })).toBeVisible();
  await page.route('**/agui', async (route) => {
    await w.getByRole('button', { name: 'Graphique' }).click(); // the user acts while the agent works
    await route.continue();
  });
  await ask(page, 'passe en graphique, par trader');
  await expect(page.locator('.tool-chip', { hasText: 'w-1 modifié à la main' })).toBeVisible();
  await expect(w.locator('h3')).toHaveText('PnL jour par desk'); // the agent's regrouping was refused

  await page.unroute('**/agui');
  const next = page.waitForRequest('**/agui');
  await ask(page, 'combien fait le PnL jour par desk ?');
  expect((await next).postDataJSON().state.conflicts).toEqual(['w-1']);
  await expect(page.locator('.msg.assistant').last()).toContainText('195 EUR'); // get_totals, same total as the grid
});

test('Cockpit : ajouter depuis la bibliothèque, retirer les MTD, annuler ; créer un graphique', async ({ page }) => {
  await page.goto('/cockpit/eqd');
  await expect(page.locator('app-widget')).toHaveCount(10);
  await ask(page, 'ajoute le PnL YTD par desk depuis la bibliothèque et retire les widgets MTD');
  await expect(page.locator('app-widget')).toHaveCount(8); // +1, -3
  await expect(widget(page, 'PnL YTD par desk')).toBeVisible();
  await expect(widget(page, 'PnL MTD par desk')).toHaveCount(0);

  await undo(page).click();
  await expect(page.locator('app-widget')).toHaveCount(10);
  await expect(widget(page, 'PnL YTD par desk')).toHaveCount(0);

  await ask(page, 'crée un graphique en barres du PnL jour par book, Equity Cash seulement');
  const created = widget(page, 'PnL jour par book · Equity Cash');
  await expect(created.locator('.highcharts-bar-series .highcharts-point')).toHaveCount(3); // scrolled into view
});

test('explique ma sélection : waterfall des facteurs, totaux seulement', async ({ page }) => {
  await page.goto('/vue/pnl-desk');
  await page.locator('.ag-row', { hasText: 'Equity Cash' }).locator('.ag-checkbox-input').first().click();
  await expect(page.locator('.selection')).toContainText('6 ligne(s) sélectionnée(s)');
  await page.getByRole('button', { name: 'Explique ma sélection' }).click();
  await expect(page.getByTestId('waterfall').locator('.highcharts-point').first()).toBeVisible();
  await expect(page.getByRole('heading', { name: /PnL explain · 6 ligne\(s\) sélectionnée\(s\)/ })).toBeVisible();
  await expect(page.locator('.msg.assistant').last()).toContainText('195 EUR');
});

test('outils du navigateur : exporter, enregistrer, ouvrir le wizard, naviguer', async ({ page }) => {
  await page.goto('/vue/pnl-desk');
  await expect(page.locator('.ag-row', { hasText: 'Total' })).toBeVisible();
  const download = page.waitForEvent('download');
  await ask(page, 'exporte ce tableau');
  expect((await download).suggestedFilename()).toBe('PnL jour par desk.csv');

  await ask(page, 'enregistre le layout sous « clôture »');
  await expect(page.getByTestId('layout-state')).toHaveText(/Version \d+/);
  await expect(page.getByLabel('Version du layout')).toContainText('· clôture');

  await ask(page, 'ouvre le cockpit eqd');
  await expect(page).toHaveURL(/\/cockpit\/eqd$/);

  await ask(page, 'prépare un widget du PnL MTD par trader, je finirai');
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('button', { name: 'Suivant' }).click();
  await expect(dialog.getByRole('checkbox', { name: 'Trader' })).toBeChecked();
  await expect(dialog.getByRole('checkbox', { name: 'PnL MTD' })).toBeChecked();
});
