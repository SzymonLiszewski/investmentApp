# API guide

Use the app origin or `http://localhost:8000` in development. Keep trailing slashes.

| Access | Common requests |
| --- | --- |
| Public | `GET /api/assets/search/?q=apple`, `GET /api/basic/AAPL/` |
| Public | `GET /api/analytics/predict/AAPL/?model=sarima` (defaults to regression when omitted) |
| Signed in | `GET /api/portfolio/composition/`, `GET /api/portfolio/watchlist/` |
| Signed in | `POST /api/portfolio/import/xtb/` or `POST /api/portfolio/import/binance/` with multipart field `file` |
| Staff | `POST /api/assets/`, `POST /api/bonds/economic-data/` |

Full routes: [base](../backend/base/urls.py) · [portfolio](../backend/portfolio/urls.py) · [analytics](../backend/analytics/urls.py).

## Sessions

Register at `POST /api/user/register/` with a username and password. For all three token requests, send `X-Requested-With: XMLHttpRequest` and retain cookies. See the [client](../frontend/src/api/client.js) for the browser flow.

1. POST the credentials to `/api/token/`. The SPA keeps the five-minute access token in memory. The seven-day refresh token arrives as an HttpOnly cookie.
2. Send `Authorization: Bearer <access>` on authenticated requests. On expiry, POST `{}` to `/api/token/refresh/` once, then retry with the new access token. Refresh rotates the cookie and revokes its predecessor.
3. POST `{}` to `/api/token/logout/` to revoke refresh and clear the cookie. Existing access tokens expire normally.

## Lists and limits

- `GET /api/assets/` and `GET /api/portfolio/transactions/` accept `?page=2&page_size=20`. Pages start at 1, default to 50 rows and cap at 100. Read `results` for the page and `count` for the filtered total. Resolve `next` and `previous` against the API origin.
- Stock history (`GET /api/stock/AAPL/`) and predictions accept `start` and `end` in YYYY-MM-DD format, up to five years through today.
- Guests share 60 requests/minute per IP. Members get 300/minute per account. [Operation limits](../backend/base/throttling.py) also apply. On HTTP 429, wait for `Retry-After` seconds.

## Configuration

- Keep `CORS_ALLOWED_ORIGINS` empty for same-origin hosting. For separate ports, list exact trusted origins separated by commas.
- Use `API_CACHE_URL` for shared limits and market caching across workers. Compose uses Redis DB 1 for the cache and DB 0 for Celery.
- The [performance stack](../tests/performance/docker-compose.yml) disables limits and market caching by default. Set `ENABLE_API_THROTTLING=true` to test HTTP 429 responses.
