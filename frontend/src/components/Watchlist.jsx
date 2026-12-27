/* eslint-disable react/prop-types */
import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import HeroSearch from './home/HeroSearch';
import { useWatchlist } from '../hooks/useWatchlist';
import { DEFAULT_STOCKS, stockLogo } from '../utils/stockLogo';
import './styles/Watchlist.css';

// Company logo inside a chip; falls back to the ticker initial.
function ChipLogo({ symbol, logo }) {
  const [failed, setFailed] = useState(false);
  if (!logo || failed) {
    return <span className="watch-chip-dot" aria-hidden="true">{symbol[0]}</span>;
  }
  return <img className="watch-chip-logo" src={logo} alt="" onError={() => setFailed(true)} />;
}

function Chip({ symbol, logo, active, onRemove }) {
  return (
    <div className="watch-chip-wrap">
      <Link
        to={`/analysis2/${symbol}/`}
        className={`watch-chip${active ? ' active' : ''}${onRemove ? ' removable' : ''}`}
      >
        <ChipLogo symbol={symbol} logo={logo} />
        {symbol}
      </Link>
      {onRemove && (
        <button
          type="button"
          className="watch-remove"
          aria-label={`Remove ${symbol} from watchlist`}
          onClick={onRemove}
        >
          ×
        </button>
      )}
    </div>
  );
}

/**
 * Search plus stock chips: the default stocks for everyone, followed by the
 * logged-in user's own watchlist, which only they can edit.
 */
function Watchlist({ activeSymbol }) {
  const { isLoggedIn, items, error, setError, add, remove } = useWatchlist();
  const [adding, setAdding] = useState(false);
  const addInputRef = useRef(null);

  useEffect(() => {
    if (adding) addInputRef.current?.focus();
  }, [adding]);

  const isDefault = (symbol) => DEFAULT_STOCKS.some((stock) => stock.symbol === symbol);
  const ownItems = items.filter((item) => !isDefault(item.symbol));

  const toggleAdding = () => {
    setError('');
    setAdding((prev) => !prev);
  };

  const handleAdd = async ({ id, symbol }) => {
    if (isDefault(symbol) || ownItems.some((item) => item.symbol === symbol)) {
      setError(`${symbol} is already on your list.`);
    } else if (!id) {
      setError(`${symbol} was not found. Pick a stock from the suggestions.`);
    } else if (await add(id)) {
      setAdding(false);
    }
  };

  return (
    <div className="watchlist">
      <div className="watchlist-row">
        <HeroSearch variant="compact" placeholder="Find your stock…" />
        <div className="watchlist-stocks">
          <div className="watchlist-chips">
            {DEFAULT_STOCKS.map(({ symbol, logo }) => (
              <Chip key={symbol} symbol={symbol} logo={logo} active={symbol === activeSymbol} />
            ))}
            {ownItems.map(({ asset_id: assetId, symbol, name }) => (
              <Chip
                key={symbol}
                symbol={symbol}
                logo={stockLogo(symbol, name)}
                active={symbol === activeSymbol}
                onRemove={() => remove(assetId)}
              />
            ))}
          </div>
          {isLoggedIn && (
            <button
              type="button"
              className="watch-add"
              aria-label="Add a stock to watchlist"
              aria-expanded={adding}
              onClick={toggleAdding}
            >
              {adding ? '×' : '+'}
            </button>
          )}
        </div>
      </div>
      {isLoggedIn && adding && (
        <HeroSearch
          variant="compact"
          placeholder="Add to watchlist…"
          label="Add to watchlist"
          inputRef={addInputRef}
          onSelect={handleAdd}
        />
      )}
      {error && <p className="watchlist-error" role="alert">{error}</p>}
    </div>
  );
}

export default Watchlist;
