"""
Django settings for running tests: SQLite in memory (no PostgreSQL required).
Set TEST_DB=postgres (as CI does) to use the PostgreSQL from POSTGRES_* instead.
Sets required env vars to test defaults before importing main settings.
"""

import os
import tempfile

os.environ.setdefault("SECRET_KEY", "test-secret-key-not-for-production")
os.environ.setdefault("DEBUG", "false")
os.environ.setdefault("ALLOWED_HOSTS", "localhost,127.0.0.1")
os.environ.setdefault("POSTGRES_DB", "")
os.environ.setdefault("POSTGRES_USER", "")
os.environ.setdefault("POSTGRES_PASSWORD", "")
os.environ.setdefault("POSTGRES_HOST", "")
os.environ.setdefault("POSTGRES_PORT", "5432")

from .settings import *

if os.environ.get("TEST_DB") != "postgres":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": ":memory:",
        }
    }

# Celery: run tasks synchronously in-process, no broker needed.
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_BROKER_URL = "memory://"

ML_MODELS_DIR = tempfile.mkdtemp(prefix="test_ml_models_")

ENABLE_API_THROTTLING = False
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
