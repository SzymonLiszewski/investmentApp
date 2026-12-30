from django.conf import settings
from rest_framework.exceptions import Throttled
from rest_framework.throttling import SimpleRateThrottle

# (guest per IP, authenticated per account)
RATES = {
    "global": ("60/min", "300/min"),
    "stock_data": ("20/min", "60/min"),
    "fundamental": ("20/min", "60/min"),
    "technical": ("20/min", "60/min"),
    "predict": ("5/min", "15/min"),
    "sarima_fit": ("1/min", "3/min"),
    "news_with_sentiment": ("10/min", "30/min"),
    "search_assets": ("30/min", "100/min"),
}
IP_RATES = {"get_token": "5/min", "register": "5/hour", "refresh": "20/min"}


class GlobalLimit(SimpleRateThrottle):
    # The rate depends on the authenticated request, unavailable at construction.
    def __init__(self):
        self.scope = "global"

    def get_cache_key(self, request, view):
        return f"limit:{self.scope}:{self.identity}"

    def allow_request(self, request, view):
        if not settings.ENABLE_API_THROTTLING:
            return True
        if self.scope not in RATES and self.scope not in IP_RATES:
            return True
        account = request.user.is_authenticated and self.scope not in IP_RATES
        self.identity = f"user:{request.user.pk}" if account else f"ip:{self.get_ident(request)}"
        self.rate = IP_RATES.get(self.scope) or RATES[self.scope][int(account)]
        self.num_requests, self.duration = self.parse_rate(self.rate)
        return super().allow_request(request, view)


class RouteLimit(GlobalLimit):
    def allow_request(self, request, view):
        self.scope = request.resolver_match.url_name if request.resolver_match else None
        return super().allow_request(request, view)


def check_sarima_limit(request):
    limit = GlobalLimit()
    limit.scope = "sarima_fit"
    if not limit.allow_request(request, None):
        raise Throttled(wait=limit.wait())
