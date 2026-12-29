import { test, expect } from '@playwright/test';
import { ForecastPage, HistoryRange } from './pages/ForecastPage';

const FORECAST_DAYS = 30;
// 1Y is the default, so it goes last: clicking it first would not reload anything
const RANGES: HistoryRange[] = ['1M', '6M', 'All', '1Y'];

test.describe('stock forecast', () => {
  // Draw the lines at once instead of animating them
  test.use({ contextOptions: { reducedMotion: 'reduce' } });

  test('regression shows the price history and the forecast for every range', async ({ page }) => {
    const forecastPage = new ForecastPage(page);

    const initial = await forecastPage.goto('AAPL');
    expect(initial.status()).toBe(200);
    await forecastPage.expectChart();

    for (const range of RANGES) {
      const response = await forecastPage.selectRange(range);
      expect(response.status(), `range ${range}`).toBe(200);
      // One flat {date: price} dict: history up to `end`, forecast after it
      const end = new URL(response.url()).searchParams.get('end')!;
      const dates = Object.keys(await response.json());
      expect(dates.filter((d) => d <= end).length, `history for ${range}`).toBeGreaterThan(0);
      expect(dates.filter((d) => d > end), `forecast for ${range}`).toHaveLength(FORECAST_DAYS);
      await forecastPage.expectChart();
    }
  });

  test('SARIMA shows the price history, forecast and confidence band for every range', async ({
    page,
  }) => {
    test.slow(); // The model is fitted anew for each of the five requests
    const forecastPage = new ForecastPage(page);
    await forecastPage.goto('AAPL');

    const initial = await forecastPage.selectModel('SARIMA');
    expect(initial.status()).toBe(200);
    await forecastPage.expectChart();

    for (const range of RANGES) {
      const response = await forecastPage.selectRange(range);
      expect(response.status(), `range ${range}`).toBe(200);
      const body = await response.json();
      expect(Object.keys(body.history).length, `history for ${range}`).toBeGreaterThan(0);
      expect(body.forecast, `forecast for ${range}`).toHaveLength(FORECAST_DAYS);
      await forecastPage.expectChart();
      await expect(forecastPage.confidenceBand).toHaveAttribute('d', /^M/);
    }
  });
});
