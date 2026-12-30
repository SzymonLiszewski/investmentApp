import { apiUrl } from '../config/api';
import apiClient from './client';

export const MIN_SEARCH_LENGTH = 2;

/**
 * Searches assets by symbol or name, best match first.
 * ETFs are stored under the 'stocks' asset type.
 *
 * The endpoint is public, so by default this skips apiClient on purpose: an expired
 * token must not break (or log the user out of) the search on the home page.
 * With `includePrivate` the request is authenticated, and the results also contain
 * the bonds this user entered by hand.
 */
export async function searchAssets(query, { assetType, limit = 20, signal, includePrivate = false } = {}) {
  const q = query.trim();
  if (q.length < MIN_SEARCH_LENGTH) return [];

  const params = new URLSearchParams({ q, limit: String(limit) });
  if (assetType) params.set('asset_type', assetType);

  const url = apiUrl(`/api/assets/search/?${params}`);
  if (includePrivate) {
    return (await apiClient.get(url, { signal })).data;
  }

  const response = await fetch(url, { signal });
  if (!response.ok) {
    throw new Error(`Asset search failed: ${response.status}`);
  }
  return response.json();
}

/**
 * Ticker to open when the user submits free text instead of picking a suggestion.
 * `results` are the search results for `query`, best match first.
 */
export function resolveSymbol(query, results) {
  const text = query.trim();
  const upper = text.toUpperCase();
  const exact =
    results.find(({ symbol }) => symbol?.toUpperCase() === upper) ??
    // "PKO" means PKO.WA
    results.find(({ symbol }) => symbol?.toUpperCase().split('.')[0] === upper);
  if (exact) return exact.symbol;

  // Text typed in capitals is a ticker we may simply not have in the database
  // (e.g. NYSE's "IBM"); don't swap it for a similar one.
  if (text === upper) return upper;
  return results[0]?.symbol ?? upper;
}
