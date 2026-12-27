import { useEffect, useState } from 'react';
import { useAuth } from '../AuthContext';
import { addToWatchlist, fetchWatchlist, removeFromWatchlist } from '../api/watchlist';

/** The logged-in user's watchlist; empty for guests. */
export function useWatchlist() {
  const { isLoggedIn } = useAuth();
  const [items, setItems] = useState([]);
  const [error, setError] = useState('');

  useEffect(() => {
    setItems([]);
    setError('');
    if (!isLoggedIn) return undefined;

    let active = true;
    fetchWatchlist()
      .then((data) => active && setItems(data))
      .catch(() => active && setError('Could not load your watchlist.'));
    return () => {
      active = false;
    };
  }, [isLoggedIn]);

  /** Returns true when the asset is on the list afterwards. */
  const add = async (assetId) => {
    setError('');
    try {
      const added = await addToWatchlist(assetId);
      setItems((prev) => [...prev.filter((item) => item.asset_id !== added.asset_id), added]);
      return true;
    } catch (err) {
      setError(err.response?.data?.asset_id?.[0] ?? 'Could not add the stock. Try again.');
      return false;
    }
  };

  const remove = async (assetId) => {
    setError('');
    try {
      await removeFromWatchlist(assetId);
      setItems((prev) => prev.filter((item) => item.asset_id !== assetId));
    } catch {
      setError('Could not remove the stock. Try again.');
    }
  };

  return { isLoggedIn, items, error, setError, add, remove };
}
