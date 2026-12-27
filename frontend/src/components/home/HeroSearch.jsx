/* eslint-disable react/prop-types */
import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { resolveSymbol, searchAssets } from '../../api/assets';
import { useAssetSearch } from '../../hooks/useAssetSearch';
import './HeroSearch.css';

// Only assets with analysis and news pages: stocks and ETFs (stored as 'stocks').
const SEARCH_OPTIONS = { assetType: 'stocks', limit: 8 };

// variant="compact" renders a smaller field without the Analyze button
// (used on the stock and news pages). Picking a stock opens `${basePath}/SYMBOL`.
const HeroSearch = ({
  variant = 'hero',
  placeholder = 'Search stocks and ETFs — e.g. AAPL, Tesla…',
  inputRef,
  basePath = '/analysis2',
}) => {
  const [searchTerm, setSearchTerm] = useState('');
  const [open, setOpen] = useState(false);
  const rootRef = useRef(null);
  const navigate = useNavigate();
  const suggestions = useAssetSearch(searchTerm, SEARCH_OPTIONS);

  useEffect(() => {
    const handleClickOutside = (event) => {
      if (rootRef.current && !rootRef.current.contains(event.target)) {
        setOpen(false);
      }
    };
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', handleClickOutside);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, []);

  const handleInputChange = (event) => {
    setSearchTerm(event.target.value);
    setOpen(true);
  };

  const goToSymbol = (symbol) => {
    setOpen(false);
    navigate(`${basePath}/${symbol.trim().toUpperCase()}`);
  };

  const handleAnalyze = async (event) => {
    event.preventDefault();
    const query = searchTerm.trim();
    if (!query) return;
    // The visible suggestions are debounced and may lag behind the typed text.
    const results = await searchAssets(query, SEARCH_OPTIONS).catch(() => []);
    goToSymbol(resolveSymbol(query, results));
  };

  return (
    <form
      className={`hero-search${variant === 'compact' ? ' hero-search-compact' : ''}`}
      ref={rootRef}
      onSubmit={handleAnalyze}
    >
      <div className="hero-search-row">
        <div className="hero-search-field">
          <svg
            className="hero-search-icon"
            viewBox="0 0 20 20"
            width="16"
            height="16"
            aria-hidden="true"
          >
            <circle cx="9" cy="9" r="6.5" fill="none" stroke="currentColor" strokeWidth="2" />
            <line x1="13.8" y1="13.8" x2="18" y2="18" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
          </svg>
          <input
            type="text"
            ref={inputRef}
            value={searchTerm}
            onChange={handleInputChange}
            onFocus={() => setOpen(true)}
            placeholder={placeholder}
            aria-label="Search stocks and ETFs"
          />
        </div>
        {variant !== 'compact' && (
          <button type="submit" className="hero-search-button">Analyze</button>
        )}
      </div>
      {open && suggestions.length > 0 && (
        <div className="hero-search-suggestions">
          {suggestions.map((stock) => (
            <button
              key={stock.symbol}
              type="button"
              className="hero-search-suggestion"
              onClick={() => goToSymbol(stock.symbol)}
            >
              <span className="hero-search-suggestion-symbol">{stock.symbol}</span>
              <span className="hero-search-suggestion-name">{stock.name}</span>
            </button>
          ))}
        </div>
      )}
    </form>
  );
};

export default HeroSearch;
