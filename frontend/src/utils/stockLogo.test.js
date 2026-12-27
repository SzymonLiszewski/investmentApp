import { describe, expect, it } from 'vitest';
import { stockLogo } from './stockLogo';

describe('stockLogo', () => {
  it('uses the exact logo of a default stock', () => {
    expect(stockLogo('AAPL', 'Something else')).toContain('/apple.com?');
  });
  it('guesses the domain from the first word of the company name', () => {
    expect(stockLogo('TSLA', 'Tesla, Inc. - Common Stock')).toContain('/Tesla.com?');
  });
  it('returns null without a company name', () => {
    expect(stockLogo('TSLA', '')).toBeNull();
    expect(stockLogo('TSLA', undefined)).toBeNull();
  });
});
