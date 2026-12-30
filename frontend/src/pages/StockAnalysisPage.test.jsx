import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import StockAnalysisPage from './StockAnalysisPage';

const TECHNICAL = { Volume: 25_000_000, SMA_50: 98, SMA_200: 95 };

vi.mock('../api/client', () => ({
  marketFetch: vi.fn(async (path) => ({
    status: 200,
    json: async () => (path.includes('/technical/') ? TECHNICAL : {}),
  })),
}));
vi.mock('../components/Watchlist', () => ({ default: () => null }));
vi.mock('../components/ForecastView', () => ({ default: () => <p>Overview content</p> }));
vi.mock('../components/FundamentalAnalysis', () => ({
  default: () => <p>Fundamental content</p>,
}));

let root;
let container;

const open = (path) =>
  act(async () =>
    root.render(
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/analysis/:ticker/*" element={<StockAnalysisPage />} />
        </Routes>
      </MemoryRouter>
    )
  );
const tabs = () => [...container.querySelectorAll('.analysis-tab')];
const clickTab = (name) =>
  act(async () =>
    tabs()
      .find((tab) => tab.textContent === name)
      .dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, button: 0 }))
  );
const activeTabs = () =>
  tabs()
    .filter((tab) => tab.classList.contains('active'))
    .map((tab) => tab.textContent);

beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);
  container = document.createElement('div');
  document.body.append(container);
  root = createRoot(container);
});

afterEach(async () => {
  await act(async () => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

describe('StockAnalysisPage tabs', () => {
  it.each(['AAPL', 'aapl', '%5EGSPC'])('highlights and shows each opened tab for %s', async (ticker) => {
    await open(`/analysis/${ticker}`);
    expect(activeTabs()).toEqual(['Overview']);
    expect(container.textContent).toContain('Overview content');

    await clickTab('Fundamental analysis');
    expect(activeTabs()).toEqual(['Fundamental analysis']);
    expect(container.textContent).toContain('Fundamental content');

    await clickTab('Technical analysis');
    expect(activeTabs()).toEqual(['Technical analysis']);
    expect(container.querySelector('.technical-view')).not.toBeNull();

    await clickTab('Overview');
    expect(activeTabs()).toEqual(['Overview']);
    expect(container.textContent).toContain('Overview content');
  });

  it('shows the volume, not the 200-day average, on the volume card', async () => {
    await open('/analysis/AAPL/technical');

    const card = [...container.querySelectorAll('.indicator-card')].find((c) =>
      c.textContent.includes('Volume')
    );
    expect(card.querySelector('.indicator-value').textContent).toBe('25.00M');
  });
});
