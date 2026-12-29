import { useEffect, useState } from 'react';
import { searchAssets } from '../api/assets';

const DEBOUNCE_MS = 250;

/** Debounced asset suggestions for `query`; an empty query gives no suggestions. */
export function useAssetSearch(query, { assetType, limit, includePrivate } = {}) {
  const [suggestions, setSuggestions] = useState([]);

  useEffect(() => {
    if (!query.trim()) {
      setSuggestions([]);
      return undefined;
    }

    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const results = await searchAssets(query, {
          assetType,
          limit,
          includePrivate,
          signal: controller.signal,
        });
        if (!controller.signal.aborted) setSuggestions(results);
      } catch (error) {
        if (controller.signal.aborted) return;
        console.error('Error searching assets:', error);
        setSuggestions([]);
      }
    }, DEBOUNCE_MS);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [query, assetType, limit, includePrivate]);

  return suggestions;
}
