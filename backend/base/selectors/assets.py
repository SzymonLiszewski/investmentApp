"""
Read-only queries for assets.
"""

from django.db.models import Case, IntegerField, Q, Value, When

from base.models import Asset


def search_assets(user, query: str, asset_type: str | None = None, limit: int = 20):
    """
    Assets visible to `user` whose symbol or name contains `query` (case-insensitive), best match
    first: exact symbol, then symbol prefix, then name prefix, then the rest.
    """
    assets = Asset.objects.visible_to(user).filter(
        Q(symbol__icontains=query) | Q(name__icontains=query)
    )
    if asset_type:
        assets = assets.filter(asset_type=asset_type)
    relevance = Case(
        When(symbol__iexact=query, then=Value(0)),
        When(symbol__istartswith=query, then=Value(1)),
        When(name__istartswith=query, then=Value(2)),
        default=Value(3),
        output_field=IntegerField(),
    )
    return assets.annotate(relevance=relevance).order_by("relevance", "symbol", "name")[:limit]
