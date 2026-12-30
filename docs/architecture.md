# Architecture

The [React router](../frontend/src/App.jsx) maps pages to URLs. The [API client](../frontend/src/api/client.js) handles sessions and retries. In production, Caddy serves the SPA and Django API under one origin.

| Django app | Responsibility |
| --- | --- |
| [base](../backend/base/) | Accounts, shared asset catalog, market data and provider integrations |
| [portfolio](../backend/portfolio/) | Transactions, imports, watchlists, valuation and risk metrics |
| [analytics](../backend/analytics/) | Forecasts, model training and news sentiment |

## How a transaction changes the chart

1. The [transaction service](../backend/portfolio/services/transaction_service.py) records the trade, updates the position and requests a rebuild from the trade date.
2. The [snapshot service](../backend/portfolio/services/portfolio_snapshots.py) invalidates affected daily values across currencies. It replays trades using historical prices and exchange rates, so a backdated trade changes only the relevant part of the chart.
3. The dashboard reads stored values. Other currencies are rebuilt when viewed. If a rebuild fails, missing dates can be filled later instead of showing stale values.

## Where market data comes from

[Provider factories](../backend/base/services/__init__.py) select live or simulated data. Calculators accept fetchers as dependencies, so tests can supply fixed prices without calling external services. [Repositories](../backend/base/infrastructure/db/) persist market history for reuse across requests.

## How forecasts are served

Celery Beat schedules [training tasks](../backend/analytics/tasks.py) through Redis. Workers store precomputed SARIMA forecasts in PostgreSQL and the shared regression model in the model volume. The [forecast endpoint](../backend/analytics/views.py) can fit SARIMA on demand when no stored forecast exists. A separate rate limit bounds this expensive fallback.
