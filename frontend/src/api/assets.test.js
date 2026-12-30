import { afterEach, describe, expect, it, vi } from 'vitest';
import { resolveSymbol, searchAssets } from './assets';
import apiClient from './client';

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('searchAssets', () => {
  it('sends the query, asset type and limit', async () => {
    const results = [{ id: 1, symbol: 'AAPL', name: 'Apple' }];
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => results });
    vi.stubGlobal('fetch', fetchMock);

    expect(await searchAssets(' apple ', { assetType: 'stocks', limit: 8 })).toEqual(results);

    const url = new URL(fetchMock.mock.calls[0][0], 'http://localhost');
    expect(url.pathname).toBe('/api/assets/search/');
    expect(Object.fromEntries(url.searchParams)).toEqual({
      q: 'apple',
      catalog: '1',
      asset_type: 'stocks',
      limit: '8',
    });
  });

  it('authenticates the request when private assets are included', async () => {
    const results = [{ id: 2, symbol: null, name: 'My bond' }];
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    const get = vi.spyOn(apiClient, 'get').mockResolvedValue({ data: results });

    expect(await searchAssets('bond', { assetType: 'bonds', includePrivate: true })).toEqual(
      results
    );
    expect(get.mock.calls[0][0]).toContain('/api/assets/search/?q=bond');
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('does not call the API for a too short query', async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    expect(await searchAssets('a ')).toEqual([]);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('throws on an error response', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status: 500 }));
    await expect(searchAssets('apple')).rejects.toThrow('500');
  });
});

describe('resolveSymbol', () => {
  const asset = (symbol) => ({ symbol });

  it('prefers the exact symbol', () => {
    expect(resolveSymbol('aapl', [asset('AAPLX'), asset('AAPL')])).toBe('AAPL');
  });
  it('matches a symbol without its exchange suffix', () => {
    expect(resolveSymbol('PKO', [asset('PKOX'), asset('PKO.WA')])).toBe('PKO.WA');
  });
  it('opens the best match for a company name', () => {
    expect(resolveSymbol('Tesla', [asset('TSLA'), asset('TSLL')])).toBe('TSLA');
  });
  it('keeps an unknown ticker typed in capitals', () => {
    expect(resolveSymbol('IBM', [asset('IBMX')])).toBe('IBM');
  });
  it('falls back to the typed text when nothing matches', () => {
    expect(resolveSymbol('ibm', [])).toBe('IBM');
  });
});
