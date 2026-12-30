# Captrivio

[![CI/CD](https://github.com/SzymonLiszewski/investmentApp/actions/workflows/pipeline.yml/badge.svg)](https://github.com/SzymonLiszewski/investmentApp/actions/workflows/pipeline.yml)
[![Tests](https://github.com/SzymonLiszewski/investmentApp/actions/workflows/tests.yml/badge.svg)](https://github.com/SzymonLiszewski/investmentApp/actions/workflows/tests.yml)
[![Playwright](https://github.com/SzymonLiszewski/investmentApp/actions/workflows/playwright.yml/badge.svg)](https://github.com/SzymonLiszewski/investmentApp/actions/workflows/playwright.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Captrivio is a personal project for tracking investments across stocks, ETFs, cryptocurrencies and Polish government bonds.
Import trades from XTB or Binance and see how your portfolio would have looked on each day since your first purchase, in any of seven currencies.

**[Try the live demo](https://captrivio.com)** · [Run locally](#getting-started) · [Engineering decisions](#engineering-decisions)

The demo uses simulated market data. You can explore stock analysis without an account.
Sign in to manage a private portfolio and watchlist. Forecasts are for educational use only.

## Features

| Area | What you can do |
| --- | --- |
| Transactions | Record trades manually or import XTB and Binance Excel reports (`.xlsx`). |
| Portfolio | Compare daily value with invested capital and inspect allocation by holding or asset class. |
| Performance | Review gains, losses, Sharpe and Sortino ratios, and alpha in your chosen currency. |
| Market analysis | Search by company or ticker, explore fundamentals and technical indicators, and save stocks to a watchlist. |
| Forecasts | Compare 30-day linear regression and SARIMA forecasts against price history. |
| News and events | Browse financial news, earnings dates and IPOs. Sentiment scoring is optional. |

## Tech stack

| Layer | Technologies |
| --- | --- |
| Frontend | React, React Router, Vite, Recharts |
| API | Python 3.12, Django, Django REST Framework, Simple JWT |
| Storage and jobs | PostgreSQL, Redis, Celery, Celery Beat |
| Analytics | pandas, NumPy, scikit-learn, statsmodels |
| Infrastructure | Docker Compose, Docker Swarm, Gunicorn, Caddy |

## Architecture

In the hosted demo, Caddy routes the React app and API through one HTTPS origin.
One Redis instance handles both caching and job delivery.
The Django backend separates the asset catalog and data providers (`base`), portfolio accounting (`portfolio`) and forecasting (`analytics`).

```mermaid
flowchart TD
    Caddy[Caddy · HTTPS] --> SPA[React frontend]
    Caddy --> API[Django REST API]
    Beat[Celery Beat] --> Broker[(Redis · broker)]
    Broker --> Worker[Celery worker]
    API --> Cache[(Redis · cache)]
    API --> DB[(PostgreSQL)]
    Worker --> DB
    Worker --> Model[(Regression model)]
    API --> Model
```

## Engineering decisions

- **Rebuild only affected days.** A backdated trade invalidates [daily snapshots](backend/portfolio/services/portfolio_snapshots.py) from the trade date onward.
  The dashboard can read stored values without replaying the entire transaction history on each visit.
- **Use historical exchange rates.** A USD holding can gain value in PLN even when its USD price stays flat.
  The [currency converter](backend/portfolio/services/currency_converter.py) supplies daily rates for historical valuations.
- **Inject market data providers.** [Factories](backend/base/services/__init__.py) select live or simulated fetchers.
  The same valuation code runs against both, so tests can reproduce price movements without calling external APIs.
- **Train overnight.** [Celery tasks](backend/analytics/tasks.py) train a shared regression model and precompute SARIMA forecasts for popular stocks.
  Other tickers can trigger an on-demand fit with a separate request limit.
- **Keep analysis public.** Redis caches repeated queries and [limits expensive operations](backend/base/throttling.py).
  Portfolio requests require a short-lived access token. The browser keeps it in memory and renews it with a rotating HttpOnly refresh cookie.

## Testing

| Suite | Coverage |
| --- | --- |
| Django and DRF | [Portfolio calculations and imports](backend/portfolio/tests/), [API permissions](backend/base/tests/) and [forecasts](backend/analytics/tests/) |
| Vitest | [API client](frontend/src/api/client.test.js), hooks and utilities |
| [Playwright](tests/e2e/) | Authentication, portfolio workflows, forecasts and watchlists in Chromium, Firefox and WebKit |
| [Apache JMeter](tests/performance/README.md) | Concurrent user scenarios, response times, throughput and error rates |

## CI/CD and monitoring

Pull requests to `main` run Ruff, Django tests against PostgreSQL and frontend tests.
On pushes to `main`, the [deployment pipeline](.github/workflows/pipeline.yml) repeats those checks, publishes images to GitHub Container Registry and deploys to Docker Swarm over SSH.
[Playwright](.github/workflows/playwright.yml) runs independently and uploads its browser report.

Prometheus collects Django request and database metrics, host metrics from Node Exporter and container metrics from cAdvisor.
Grafana displays the results. Separate [health checks](backend/backend/health.py) distinguish a running API from one ready to serve requests.

## Getting started

Run either setup from the repository root with Docker Compose.

### Local demo

Use published images with simulated data and a sample portfolio. No API keys are required.

```sh
docker compose -f docker/docker-compose.demo.yml up -d
```

Allow a few minutes for the initial import, then open [localhost](http://localhost) and sign in with `demo` / `Demo123!`.
These credentials are for the local demo.

### Development

Build from the checked-out source with live market data providers and background workers.

```sh
docker compose -f docker/docker-compose.dev.yml up -d --build --wait
```

Open [the app](http://localhost:5173) and register an account. Check [API readiness](http://localhost:8000/health/ready/) if startup takes longer than expected.

## Documentation

- [Development](docs/development.md) — local setup without Docker, provider keys and test commands
- [Architecture](docs/architecture.md) — transaction processing, historical valuation and model storage
- [API guide](docs/api.md) — access, sessions, pagination and rate limits
- [Deployment](docs/deployment.md) — GitHub Actions, Swarm configuration and monitoring

## License

[MIT](LICENSE)
