import apiClient from './client';

const WATCHLIST_PATH = '/api/portfolio/watchlist/';

/** Items are { asset_id, symbol, name }, in the order they were added. */
export async function fetchWatchlist() {
  return (await apiClient.get(WATCHLIST_PATH)).data;
}

export async function addToWatchlist(assetId) {
  return (await apiClient.post(WATCHLIST_PATH, { asset_id: assetId })).data;
}

export async function removeFromWatchlist(assetId) {
  await apiClient.delete(`${WATCHLIST_PATH}${assetId}/`);
}
