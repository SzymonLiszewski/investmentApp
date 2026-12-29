import { Page, Locator, Response, expect } from '@playwright/test';

export type ForecastModel = 'Regression' | 'SARIMA';
export type HistoryRange = '1M' | '6M' | '1Y' | 'All';

export class ForecastPage {
  readonly page: Page;
  readonly chart: Locator;
  readonly priceLine: Locator;
  readonly forecastLine: Locator;
  readonly confidenceBand: Locator;
  readonly errorMessage: Locator;

  constructor(page: Page) {
    this.page = page;
    this.chart = page.locator('.chart-card .chart-area');
    // Recharts lines have no accessible name, so they are told apart by colour
    this.priceLine = this.chart.locator('path.recharts-line-curve[stroke="#6d4fd2"]');
    this.forecastLine = this.chart.locator('path.recharts-line-curve[stroke="#3da06c"]');
    this.confidenceBand = this.chart.locator('path.recharts-area-area');
    this.errorMessage = page.getByText('Could not load forecast');
  }

  /** Opens the analysis page and returns the initial forecast response. */
  async goto(ticker: string): Promise<Response> {
    return this.waitingForForecast(() => this.page.goto(`/analysis2/${ticker}/`));
  }

  async selectModel(model: ForecastModel): Promise<Response> {
    const group = this.page.getByRole('group', { name: 'Forecast model' });
    return this.waitingForForecast(() => group.getByRole('button', { name: model }).click());
  }

  async selectRange(range: HistoryRange): Promise<Response> {
    const group = this.page.getByRole('group', { name: 'History range' });
    return this.waitingForForecast(() =>
      group.getByRole('button', { name: range, exact: true }).click(),
    );
  }

  async expectChart() {
    await expect(this.errorMessage).toHaveCount(0);
    await expect(this.priceLine).toHaveAttribute('d', /^M/);
    await expect(this.forecastLine).toHaveAttribute('d', /^M/);
  }

  private async waitingForForecast(action: () => Promise<unknown>): Promise<Response> {
    // Wait for the request sent by this action: a late response to an earlier one doesn't count
    const request = this.page.waitForRequest((r) => r.url().includes('/api/analytics/predict/'));
    await action();
    const response = await (await request).response();
    if (!response) throw new Error('The forecast request failed');
    return response;
  }
}
