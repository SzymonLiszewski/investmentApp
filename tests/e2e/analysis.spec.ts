import { expect, test } from '@playwright/test';

test('analysis defaults to Apple and tabs stay on the selected stock', async ({ page }) => {
  await page.goto('/analysis');
  await expect(page).toHaveURL('/analysis/AAPL/');
  const tabs = page.getByRole('navigation', { name: 'Stock analysis sections' });
  await expect(tabs.getByText('Overview')).toHaveAttribute('aria-current', 'page');
  await tabs.getByText('Fundamental analysis').click();
  await expect(page).toHaveURL('/analysis/AAPL/fundamental');
  await expect(page.locator('.fundamental-view')).toBeVisible();
  await tabs.getByText('Technical analysis').click();
  await expect(page).toHaveURL('/analysis/AAPL/technical');
  await expect(page.locator('.technical-view')).toBeVisible();
  await tabs.getByText('Overview').click();
  await expect(page.locator('.forecast-grid')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Overview' })).toHaveAttribute('aria-current', 'page');
});

test('legacy stock links preserve the ticker, tab, query and fragment', async ({ page }) => {
  await page.goto('/analysis2/MSFT/technical/?range=1Y#chart');
  await expect(page).toHaveURL('/analysis/MSFT/technical/?range=1Y#chart');
  await expect(page.locator('.stock-sub')).toHaveText('MSFT');
  await expect(page.locator('.technical-view')).toBeVisible();
  await page.goto('/analysis2/NVDA');
  await expect(page).toHaveURL('/analysis/NVDA');
  await expect(page.locator('.forecast-grid')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Overview' })).toHaveAttribute('aria-current', 'page');
});
