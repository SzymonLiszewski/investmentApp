import { useCallback, useEffect, useState } from 'react';
import apiClient from '../api/client';

// The refresh is usually fast; mention it only when it takes longer than this
const SHOW_UPDATING_AFTER_MS = 500;
// -100 is shown as "No data" by IndicatorsGaugeChart
const NO_INDICATORS = { sharpe: -100, sortino: -100, alpha: -100 };

/**
 * Value history and risk indicators in the given currency. Shows what is already
 * saved, then asks the backend to add the missing days and loads the result.
 *
 * status: 'loading' | 'updating' (loading for longer) | 'idle' (up to date)
 *   | 'incomplete' (no exchange rate for missingDays) | 'failed'
 */
export default function useValueHistory(currency) {
  const [history, setHistory] = useState([]);
  const [indicators, setIndicators] = useState(NO_INDICATORS);
  const [status, setStatus] = useState('loading');
  const [missingDays, setMissingDays] = useState(0);
  const [attempt, setAttempt] = useState(0);

  // Values in the previous currency must not stay under the new one's label
  useEffect(() => {
    setHistory([]);
    setIndicators(NO_INDICATORS);
  }, [currency]);

  useEffect(() => {
    // Set to false once another currency is picked: late responses are then ignored
    let active = true;
    const params = { currency };

    const load = async (url, show) => {
      const response = await apiClient.get(url, { params });
      if (active) show(response.data);
    };
    const loadHistory = () => load('/api/portfolio/value-history/', setHistory);
    const loadIndicators = () => load('/api/portfolio/indicators/', setIndicators);

    const update = async () => {
      let failed = false;
      const attemptTo = async (action) => {
        try {
          return await action();
        } catch (error) {
          console.error('Error updating value history:', error);
          failed = true;
          return null;
        }
      };

      setStatus('loading');
      const timer = setTimeout(() => active && setStatus('updating'), SHOW_UPDATING_AFTER_MS);

      await loadHistory().catch(() => {}); // loaded again below
      const refreshed =
        active && (await attemptTo(() => apiClient.post('/api/portfolio/value-history/refresh/', params)));
      if (active) {
        await Promise.all([attemptTo(loadHistory), attemptTo(loadIndicators)]);
      }

      clearTimeout(timer);
      if (!active) return;
      const missing = refreshed?.data.missing_days ?? 0;
      setMissingDays(missing);
      if (failed) setStatus('failed');
      else setStatus(missing > 0 ? 'incomplete' : 'idle');
    };
    update();

    return () => {
      active = false;
    };
  }, [currency, attempt]);

  const retry = useCallback(() => setAttempt((n) => n + 1), []);

  return { history, indicators, status, missingDays, retry };
}
