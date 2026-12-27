const logoUrl = (domain) => `https://img.logo.dev/${domain}?token=pk_F06zMPFbR5yUJmwRi1Y-Jg`;

/** Stocks everyone sees in the watchlist row of the analysis page. */
export const DEFAULT_STOCKS = [
  { symbol: 'AAPL', logo: logoUrl('apple.com') },
  { symbol: 'NVDA', logo: logoUrl('nvidia.com') },
  { symbol: 'MSFT', logo: logoUrl('microsoft.com') },
];

/**
 * logo.dev URL of a stock: exact for the default stocks, otherwise the domain
 * is guessed from the company name. Null when there is no name to guess from.
 */
export function stockLogo(symbol, companyName) {
  const known = DEFAULT_STOCKS.find((stock) => stock.symbol === symbol);
  if (known) return known.logo;
  const firstWord = companyName?.replace(/[.,/#!$%^&*;:{}=\-_`~()]/g, '').trim().split(' ')[0];
  return firstWord ? logoUrl(`${firstWord}.com`) : null;
}
