const DAY_MS = 24 * 60 * 60 * 1000;

/**
 * Insert { date, total_value: null, total_invested: null } for days missing from a
 * value history sorted by date, so that the chart shows a gap instead of a line.
 */
export function fillDateGaps(history) {
  const result = [];
  let expected = null;
  for (const point of history) {
    const time = Date.parse(point.date);
    for (; expected !== null && expected < time; expected += DAY_MS) {
      const date = new Date(expected).toISOString().slice(0, 10);
      result.push({ date, total_value: null, total_invested: null });
    }
    result.push(point);
    expected = time + DAY_MS;
  }
  return result;
}
