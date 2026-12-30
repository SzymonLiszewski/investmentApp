import { test as base, expect } from '@playwright/test';
import { AddAssetPage } from './pages/AddAssetPage';
import { PortfolioPage } from './pages/PortfolioPage';
import { AuthTokens, createUser, loginViaApi, uniqueUsername, VALID_PASSWORD } from './utils';

export interface TestUser {
  username: string;
  password: string;
  tokens: AuthTokens;
}

interface Fixtures {
  /** A brand-new user with no transactions. */
  user: TestUser;
  portfolioPage: PortfolioPage;
  addAssetPage: AddAssetPage;
}

// Use the browser context's cookie jar for the API login.
export const test = base.extend<Fixtures>({
  user: async ({ context }, use) => {
    const username = uniqueUsername('e2e_portfolio');
    await createUser(context.request, username);
    const tokens = await loginViaApi(context.request, username);
    await use({ username, password: VALID_PASSWORD, tokens });
  },

  page: async ({ page, user }, use) => {
    await page.addInitScript((name) => {
      if (!sessionStorage.getItem('initialized')) {
        localStorage.setItem('hasSession', name);
        sessionStorage.setItem('initialized', '1');
      }
    }, user.username);
    await use(page);
  },

  portfolioPage: async ({ page }, use) => {
    await use(new PortfolioPage(page));
  },

  addAssetPage: async ({ page }, use) => {
    await use(new AddAssetPage(page));
  },
});

export { expect };
