import { test as guestTest } from '@playwright/test';
import { test, expect } from './fixtures';
import { API_URL } from './utils';

const ADD_BUTTON = 'Add a stock to watchlist';

guestTest('a guest sees only the default stocks', async ({ page }) => {
  await page.goto('/analysis2/AAPL/');

  for (const symbol of ['AAPL', 'NVDA', 'MSFT']) {
    await expect(page.getByRole('link', { name: symbol, exact: true })).toBeVisible();
  }
  await expect(page.getByRole('button', { name: ADD_BUTTON })).toHaveCount(0);
});

test('a user can add a stock to the watchlist and remove it', async ({ page, request }) => {
  // The e2e database has no stocks to suggest; a unique symbol keeps reruns independent.
  const symbol = `W${Date.now().toString(36).toUpperCase()}`;
  const created = await request.post(`${API_URL}/api/assets/`, {
    data: { symbol, name: `Watched ${symbol}`, asset_type: 'stocks' },
  });
  expect(created.ok()).toBeTruthy();

  const chip = page.getByRole('link', { name: symbol, exact: true });
  const addInput = page.getByLabel('Add to watchlist', { exact: true });

  await page.goto('/analysis2/AAPL/');
  await page.getByRole('button', { name: ADD_BUTTON }).click();
  await addInput.fill(symbol);
  await page.getByRole('button', { name: `Watched ${symbol}` }).click();

  await expect(chip).toBeVisible();
  await expect(addInput).toHaveCount(0);
  await expect(page).toHaveURL('/analysis2/AAPL/');

  await page.reload();
  await expect(chip).toBeVisible();

  // Adding it again only explains why nothing happened.
  await page.getByRole('button', { name: ADD_BUTTON }).click();
  await addInput.fill(symbol);
  await addInput.press('Enter');
  await expect(page.getByRole('alert')).toHaveText(`${symbol} is already on your list.`);

  await page.getByRole('button', { name: `Remove ${symbol} from watchlist` }).click();
  await expect(chip).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole('button', { name: ADD_BUTTON })).toBeVisible();
  await expect(chip).toHaveCount(0);
});
