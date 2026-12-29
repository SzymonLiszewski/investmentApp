/* eslint-disable react/prop-types */
function message(status, currency, missingDays) {
  if (status === 'updating') {
    return `Updating your history in ${currency}. This may take a moment.`;
  }
  if (status === 'incomplete') {
    const days = missingDays === 1 ? '1 day' : `${missingDays} days`;
    return `No data for ${days}: the exchange rate to ${currency} is unavailable.`;
  }
  return "Couldn't update your portfolio history.";
}

/** Bubble above the history chart; see useValueHistory for the statuses. */
function HistoryStatus({ status, currency, missingDays, onRetry }) {
  if (status === 'idle' || status === 'loading') return null;
  const updating = status === 'updating';

  return (
    <div className="historyStatus" role={updating ? 'status' : 'alert'}>
      <span>{message(status, currency, missingDays)}</span>
      {!updating && (
        <button type="button" className="historyStatusRetry" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  );
}

export default HistoryStatus;
