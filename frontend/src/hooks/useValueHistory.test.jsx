/* eslint-disable react/prop-types */
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import apiClient from '../api/client';
import HistoryStatus from '../components/portfolio/HistoryStatus';
import useValueHistory from './useValueHistory';

vi.mock('../api/client', () => ({ default: { get: vi.fn(), post: vi.fn() } }));

let root;
let container;
let refreshes; // pending refresh requests by currency

function Harness({ currency }) {
  const { history, indicators, status, missingDays, retry } = useValueHistory(currency);
  return (
    <>
      <HistoryStatus {...{ status, currency, missingDays }} onRetry={retry} />
      <output>{`${history.map((p) => p.currency)}|${indicators.sharpe}`}</output>
    </>
  );
}

const show = (currency) => act(async () => root.render(<Harness currency={currency} />));
const wait = (ms) => act(() => vi.advanceTimersByTimeAsync(ms));
const finish = (currency, missing_days = 0) =>
  act(async () => refreshes[currency].resolve({ data: { missing_days } }));
const output = () => container.querySelector('output').textContent;
const bubble = () => container.querySelector('.historyStatus')?.textContent;

beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);
  vi.useFakeTimers();
  vi.spyOn(console, 'error').mockImplementation(() => {});
  refreshes = {};
  const saved = new Set();
  apiClient.get.mockImplementation(async (url, { params: { currency } }) => {
    if (url.includes('indicators')) return { data: { sharpe: 1, sortino: 1, alpha: 1 } };
    return { data: saved.has(currency) ? [{ date: '2026-01-01', currency }] : [] };
  });
  apiClient.post.mockImplementation(
    (_url, { currency }) =>
      new Promise((resolve, reject) => {
        refreshes[currency] = {
          resolve: (response) => {
            saved.add(currency);
            resolve(response);
          },
          reject,
        };
      })
  );
  container = document.createElement('div');
  root = createRoot(container);
});

afterEach(async () => {
  await act(async () => root.unmount());
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('useValueHistory', () => {
  it('loads the history and indicators after the refresh', async () => {
    await show('USD');
    expect(output()).toBe('|-100');

    await finish('USD');

    expect(output()).toBe('USD|1');
  });

  it('shows the bubble only when the refresh takes long, and hides it afterwards', async () => {
    await show('USD');
    await wait(400);
    expect(bubble()).toBeUndefined();

    await wait(200);
    expect(bubble()).toContain('Updating your history in USD');

    await finish('USD');
    expect(bubble()).toBeUndefined();
  });

  it('ignores a late response for the previous currency', async () => {
    await show('USD');
    await show('EUR');
    await finish('EUR');

    await finish('USD', 5);

    expect(output()).toBe('EUR|1');
    expect(bubble()).toBeUndefined();
  });

  it('says how many days have no exchange rate', async () => {
    await show('USD');
    await finish('USD', 3);

    expect(bubble()).toContain('No data for 3 days');
  });

  it('offers another try after a failure', async () => {
    await show('USD');
    await act(async () => refreshes.USD.reject(new Error('offline')));
    expect(bubble()).toContain("Couldn't update");

    await act(async () => container.querySelector('button').click());
    await finish('USD');

    expect(bubble()).toBeUndefined();
    expect(output()).toBe('USD|1');
  });
});
