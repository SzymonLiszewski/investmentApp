"""Internal probes served directly by Django, outside DRF authentication and quotas."""

import logging

from django.conf import settings
from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe
from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry

logger = logging.getLogger(__name__)


@never_cache
@require_safe
def live(request):
    return JsonResponse({"status": "ok"})


def check_database():
    if connection.vendor != "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return

    # Keep probe timeouts separate from application queries and transactions.
    probe = connection.copy()
    probe.settings_dict["OPTIONS"].update(connect_timeout=2, options="-c statement_timeout=1000")
    try:
        with probe.cursor() as cursor:
            cursor.execute("SELECT 1")
    finally:
        probe.close()


def check_cache():
    config = settings.CACHES["default"]
    if config["BACKEND"] != "django.core.cache.backends.redis.RedisCache":
        return
    with Redis.from_url(
        config["LOCATION"],
        socket_connect_timeout=1,
        socket_timeout=1,
        retry=Retry(NoBackoff(), 0),
    ) as client:
        client.ping()


@never_cache
@require_safe
def ready(request):
    try:
        check_database()
        check_cache()
    except (DatabaseError, RedisError, OSError, ValueError):
        logger.exception("Readiness check failed")
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ready"})
