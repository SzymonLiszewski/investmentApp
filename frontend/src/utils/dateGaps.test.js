import { describe, expect, it } from 'vitest';
import { fillDateGaps } from './dateGaps';

const point = (date) => ({ date, total_value: 1, total_invested: 1 });
const gap = (date) => ({ date, total_value: null, total_invested: null });

describe('fillDateGaps', () => {
  it('adds empty points for missing days, also across a clock change', () => {
    expect(fillDateGaps([point('2026-03-27'), point('2026-03-30')])).toEqual([
      point('2026-03-27'),
      gap('2026-03-28'),
      gap('2026-03-29'),
      point('2026-03-30'),
    ]);
  });

  it('leaves a complete or empty history as it is', () => {
    const complete = [point('2025-12-31'), point('2026-01-01')];
    expect(fillDateGaps(complete)).toEqual(complete);
    expect(fillDateGaps([])).toEqual([]);
  });
});
