# Build context: backend/ (docker-compose uses context: ./backend)
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    && rm -rf /var/lib/apt/lists/*

# The venv lives outside /app, because docker-compose.dev.yml mounts the host's backend/ there.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 \
    PATH="/opt/venv/bin:$PATH"

# No ML stack here (use ENABLE_ML_FUNCTIONS=false); it is the "ml" extra in pyproject.toml.
COPY pyproject.toml uv.lock ./
RUN --mount=from=ghcr.io/astral-sh/uv:0.14.0,source=/uv,target=/bin/uv \
    uv sync --locked --no-dev --no-cache

COPY . .

# Run as non-root user
# /models is the mountpoint for the shared trained-models volume; pre-create it
# owned by appuser so the named volume inherits writable ownership.
RUN adduser --disabled-password --gecos "" appuser \
    && chown -R appuser:appuser /app \
    && mkdir -p /models \
    && chown appuser:appuser /models
USER appuser

EXPOSE 8000

# Default: gunicorn (override in docker-compose.dev.yml with runserver)
CMD ["gunicorn", "backend.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2", "--threads", "2"]
