import { expect, test, type Page } from '@playwright/test';

async function ask(page: Page, question: string) {
  await page.getByLabel('Votre question').fill(question);
  await page.keyboard.press('Enter');
  await expect(page.getByRole('status')).toHaveCount(0); // the run is over
}

test('question → cockpit → second tour → drill → sélection expliquée', async ({ page }) => {
  await page.goto('/');

  // 1. AG-UI → A2A → MCP: KPI, chart and grid agree on 210 EUR, a figure you can check by hand.
  await ask(page, 'PnL du book EQ-PAR-01 par trader');
  await expect(page.getByTestId('kpi-pnl_daily')).toHaveText(/^210\s€$/);
  await expect(page.locator('.ag-row', { hasText: 'Total' })).toContainText(/210\s€/);
  await expect(page.locator('[data-testid=pnl-chart] .highcharts-point')).toHaveCount(2); // Alice 130, Bob 80

  // 2. Second turn on the same surface: regroup and add a measure.
  await ask(page, 'Groupe par trader et ajoute le MTD');
  await expect(page.getByTestId('kpi-pnl_mtd')).toHaveText(/^210\s€$/);
  await expect(page.locator('[data-surface]')).toHaveCount(1);

  // 3. Click on a bar: deterministic drill-down, no LLM.
  await ask(page, 'PnL d’hier par desk');
  await expect(page.getByTestId('kpi-pnl_daily')).toHaveText(/^195\s€$/);
  await page.locator('[data-testid=pnl-chart] .highcharts-point').first().click();
  await expect(page.getByRole('heading', { name: /par book · Equity Cash/ })).toBeVisible();
  await expect(page.locator('.kpi.warning')).toContainText('Erin'); // missing close is shown, not interpolated

  // 4. A manual selection stays explainable.
  await page.locator('.ag-row', { hasText: 'EQ-PAR-01' }).locator('.ag-checkbox-input').first().click();
  await page.getByRole('button', { name: 'Explique ma sélection' }).click();
  await expect(page.getByTestId('waterfall')).toBeVisible();
  await expect(page.locator('.msg.assistant').last()).toContainText('210 EUR');
});

test('export sans grille : refusé et dit, aucun téléchargement', async ({ page }) => {
  await page.goto('/');
  let downloads = 0;
  page.on('download', () => downloads++);
  await ask(page, 'Exporte en CSV');
  await expect(page.locator('.msg.assistant').last()).toContainText('aucune grille affichée');
  expect(downloads).toBe(0);
});
