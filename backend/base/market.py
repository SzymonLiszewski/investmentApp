from datetime import date, timedelta
from functools import wraps
from hashlib import sha256

from django.conf import settings
from django.core.cache import cache
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response


def chart_range(request):
    try:
        end = date.fromisoformat(request.query_params.get("end", date.today().isoformat()))
        start = date.fromisoformat(
            request.query_params.get("start", (end - timedelta(days=365)).isoformat())
        )
    except (ValueError, OverflowError) as exc:
        raise ValidationError({"error": "Invalid date. Use YYYY-MM-DD"}) from exc
    if start > end or (end - start).days > 1827 or start.year < 1900 or end > date.today():
        raise ValidationError({"error": "Use up to five years of historical dates, start <= end."})
    return start, end


def public_market_data(*params, chart=False):
    """Cache successful, user-independent data only, after DRF permissions and limits."""

    def decorate(view):
        @wraps(view)
        def cached(request, **kwargs):
            if chart:
                kwargs["start_date"], kwargs["end_date"] = chart_range(request)
            if not settings.MARKET_CACHE_SECONDS:
                return view(request, **kwargs)
            key = (view.__name__, kwargs, [request.query_params.get(p) for p in params])
            cache_key = "market:" + sha256(repr(key).encode()).hexdigest()
            data = cache.get(cache_key)
            if data is not None:
                return Response(data)
            response = view(request, **kwargs)
            if response.status_code == 200:
                cache.set(cache_key, response.data, timeout=settings.MARKET_CACHE_SECONDS)
            return response

        return cached

    return decorate
