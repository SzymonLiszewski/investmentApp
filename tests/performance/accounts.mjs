/**
 * Creates the loadtest_* accounts through the public API, for targets where
 * `manage.py seed_load_test` cannot be run. There is no API to delete them:
 * use Django admin or `manage.py seed_load_test --delete`.
 */
import { randomBytes } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname } from 'node:path';

const PARALLEL = 3; // gentle on purpose: this is preparation, not the test

const daysAgo = (days) => new Date(Date.now() - days * 86_400_000).toISOString().slice(0, 10);

// Similar to the demo user's portfolio (seed_demo_transactions). Buys come before sells.
// Only symbols from the seeds: an unknown one would create a new asset.
const TRANSACTIONS = [
  { symbol: 'AAPL', asset_type: 'stocks', transactionType: 'B', quantity: 10, price: 100, date: daysAgo(30) },
  { symbol: 'AAPL', asset_type: 'stocks', transactionType: 'B', quantity: 5, price: 105, date: daysAgo(20) },
  { symbol: 'TSLA', asset_type: 'stocks', transactionType: 'B', quantity: 20, price: 25, date: daysAgo(15) },
  { symbol: 'BTC', asset_type: 'cryptocurrencies', transactionType: 'B', quantity: 0.05, price: 40000, date: daysAgo(14) },
  { symbol: 'AAPL', asset_type: 'stocks', transactionType: 'S', quantity: 5, price: 110, date: daysAgo(10) },
];

/** The password generated for this target earlier, or a new one saved to `file`. */
export function accountPassword(file) {
  if (existsSync(file)) return JSON.parse(readFileSync(file, 'utf8')).password;
  const password = `Lt1-${randomBytes(12).toString('base64url')}`;
  mkdirSync(dirname(file), { recursive: true });
  writeFileSync(file, JSON.stringify({ password }));
  return password;
}

/** Makes sure loadtest_1..count exist with a portfolio; safe to repeat. */
export async function createAccounts(origin, count, password) {
  const call = async (method, path, { body, token } = {}) => {
    const response = await fetch(origin + path, {
      method,
      headers: {
        'Content-Type': 'application/json',
        'X-Requested-With': 'XMLHttpRequest',
        ...(token && { Authorization: `Bearer ${token}` }),
      },
      body: body && JSON.stringify(body),
      signal: AbortSignal.timeout(60_000),
    });
    const text = await response.text();
    return { ok: response.ok, status: response.status, text, json: () => JSON.parse(text) };
  };
  const expectOk = (response, what) => {
    if (!response.ok) throw new Error(`${what}: HTTP ${response.status} ${response.text.slice(0, 200)}`);
    return response;
  };

  let created = 0;
  const prepare = async (number) => {
    const username = `loadtest_${number}`;
    const credentials = { username, password };
    let login = await call('POST', '/api/token/', { body: credentials });
    if (login.status === 401) {
      expectOk(
        await call('POST', '/api/user/register/', { body: credentials }),
        `Registering ${username} (if it already exists, pass its --password)`
      );
      created += 1;
      login = await call('POST', '/api/token/', { body: credentials });
    }
    const token = expectOk(login, `Logging in as ${username}`).json().access;
    const path = '/api/portfolio/transactions/';
    const { count: existing } = expectOk(
      await call('GET', path, { token }), `Reading ${username}`
    ).json();
    if (!Number.isSafeInteger(existing) || existing < 0) {
      throw new Error(`Invalid transaction count for ${username}`);
    }
    for (const transaction of TRANSACTIONS.slice(existing)) {
      expectOk(
        await call('POST', path, { token, body: { ...transaction, name: transaction.symbol } }),
        `Adding a transaction for ${username}`
      );
    }
  };

  const queue = Array.from({ length: count }, (_, index) => index + 1);
  await Promise.all(
    Array.from({ length: PARALLEL }, async () => {
      while (queue.length) await prepare(queue.shift());
    })
  );
  return created;
}
