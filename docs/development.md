# Local development

Run commands from the repository root. Choose one setup.

## Docker Compose

| Goal | Command | Open |
| --- | --- | --- |
| Try published images with sample holdings | `docker compose -f docker/docker-compose.demo.yml up -d` | [Demo](http://localhost) · `demo` / `Demo123!` |
| Develop from source with live providers and Celery | `docker compose -f docker/docker-compose.dev.yml up -d --build --wait` | [Frontend](http://localhost:5173) · [API readiness](http://localhost:8000/health/ready/) |

Both stacks migrate and seed PostgreSQL. The demo runs Redis without Celery. To stop a stack, replace `up` and its options with `down`. Named database volumes persist.

Dev includes [pgAdmin](http://localhost:5050) (`admin@stocksense.com` / `admin`). Connect to host `db` with `stocksense` as database, user and password.

## Without Docker

Use Python 3.12, uv, Node.js 24 and PostgreSQL. Create a database and user, then copy [`.env.example`](../.env.example) to `.env`. Set `SECRET_KEY` and the `POSTGRES_*` values. For simulated quotes, FX, news and calendar data, set `USE_MOCK_DATA_FETCHER=true`.

Backend (uv loads the root `.env` explicitly):

```sh
cd backend
uv sync --locked
uv run --env-file ../.env python manage.py migrate
uv run --env-file ../.env python manage.py seed_polish_stocks
uv run --env-file ../.env python manage.py runserver
```

Frontend, in a second terminal: `cd frontend && npm ci && npm run dev`. Open [localhost:5173](http://localhost:5173) and register. Use the same hostname for the app and API so the session cookie works.

### Optional services

Live quotes use yfinance. Alpha Vantage supplies calendar events and NewsData is an optional news source. See [provider selection](../backend/base/services/__init__.py).

For scheduled work, start Redis and run each command in its own terminal from `backend/`:

```sh
uv run --env-file ../.env celery -A backend worker
uv run --env-file ../.env celery -A backend beat
```

## Checks

- Backend, from `backend/`: `uv run python manage.py test --settings=backend.settings_test` uses SQLite by default. Run `uv run ruff check .` and `uv run ruff format --check .` before committing.
- Frontend, from `frontend/`: `npm test` and `npm run build`.
- [Playwright setup](../.github/workflows/playwright.yml) · [JMeter scenarios](../tests/performance/README.md)
