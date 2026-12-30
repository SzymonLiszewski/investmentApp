# Load test (JMeter)

Measures response times, throughput and error rate for a growing number of
concurrent users. Needs Node 20+, Java 8+ and, for the local target, Docker.
JMeter itself is downloaded on the first run (or taken from `JMETER_HOME`).

## Running (from the repo root)

```bash
docker compose -f tests/performance/docker-compose.yml up -d --build --wait
node tests/performance/run.mjs smoke    # 3 users, 30 s: does everything work?
node tests/performance/run.mjs steps    # 10, 25, 50, 100, 200 users, 60 s each
docker compose -f tests/performance/docker-compose.yml down -v
```

The local performance backend defaults to `ENABLE_API_THROTTLING=false` and
`MARKET_CACHE_SECONDS=0` so repeated forecasts exercise the model. To test limits,
set `ENABLE_API_THROTTLING=true` when starting Compose. Guests share the load
generator's IP and 429 responses count as errors. Use a shared Redis cache for
consistent limits across multiple workers. JMeter keeps rotating refresh cookies
per thread. Use a dedicated test database, separate from Playwright.

Other profiles: `soak` (25 users, 30 min) and `sarima` (on-demand SARIMA only).
Options: `--users 10,20`, `--duration 120`, `--ramp 15`, `--url`, `--setup`, `--accounts`, `--password`.

Results go to `results/<time>-<profile>/`: `summary.md`, plus JMeter's HTML
report for every step. The summary leaves out the ramp-up; the HTML report does not.

## What it simulates

| Users | Scenario |
|--:|---|
| 60% | Guest: home, search, analysis with the regression forecast, technical, news |
| 35% | Logged in: portfolio, analysis with the watchlist |
| 5% | Writing: adds a transaction, adds to and removes from the watchlist |

Users wait 3–8 s between pages. `Page: …` rows are whole pages, other rows single
requests. A step passes (✅) when errors are at most 1% and the p95 of every request is
at most 1 s (3 s for forecasts, portfolio calculations and adding a transaction).
Larger steps are skipped once errors exceed 5% or the overall p95 exceeds 10 s.

Keep in mind:
- market data is mocked, so delays in fetching market data are not included;
- the local stack has no Celery, so there is no nightly-trained forecast model as in production;
- a page's requests run one after another, while a browser sends them in parallel;
- JMeter and the local server share one computer, so treat local numbers as a guide.

## Testing a server

The target needs `USE_MOCK_DATA_FETCHER=true` and the test accounts. A load test can
make the site unavailable: back up the database, agree on a time, never run it from CI.

```bash
node tests/performance/run.mjs smoke --url https://<host> --allow-remote --setup
node tests/performance/run.mjs steps --url https://<host> --allow-remote --setup
```

`--setup` creates the missing `loadtest_*` accounts and their portfolios through the public
API, with a random password saved in `results/accounts-<host>.json`. With access to the
server, `python manage.py seed_load_test --users 200 --password '<secret>'` does the same
faster; then pass that `--password` instead of `--setup`.

The API cannot delete accounts. Afterwards run `python manage.py seed_load_test --delete`
(removes only `loadtest_*`) or delete them in Django admin.
