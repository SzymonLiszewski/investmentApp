from rest_framework import generics
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from ..models import Asset
from ..permissions import IsAdminOrReadOnly
from ..selectors.assets import search_assets
from ..serializers import AssetSerializer


class AssetCreate(generics.ListCreateAPIView):
    queryset = Asset.objects.all()
    serializer_class = AssetSerializer
    permission_classes = [IsAdminOrReadOnly]

    def get_queryset(self):
        queryset = Asset.objects.visible_to(self.request.user)
        symbol = self.request.query_params.get("symbol", None)
        name = self.request.query_params.get("name", None)
        asset_type = self.request.query_params.get("asset_type", None)
        if symbol:
            queryset = queryset.filter(symbol=symbol)
        if name:
            queryset = queryset.filter(name=name)
        if asset_type:
            queryset = queryset.filter(asset_type=asset_type)
        return queryset.order_by("symbol", "id")

    def perform_create(self, serializer):
        return super().perform_create(serializer)


@api_view(["GET"])
@permission_classes([AllowAny])
def searchAssets(request):
    """Search for assets by symbol or name (partial match, case-insensitive)."""
    query = request.query_params.get("q", "").strip()
    asset_type = request.query_params.get("asset_type", None)
    try:
        limit = max(1, min(int(request.query_params.get("limit", 20)), 50))
    except ValueError:
        return Response({"error": "Invalid limit"}, status=400)
    if len(query) < 2:
        return Response({"error": "Search query must be at least 2 characters long"}, status=400)
    user = None if request.query_params.get("catalog") == "1" else request.user
    assets = search_assets(user, query, asset_type=asset_type, limit=limit)
    return Response(AssetSerializer(assets, many=True).data)
