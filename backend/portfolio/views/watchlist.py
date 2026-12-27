from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ..selectors.watchlist import get_watchlist
from ..serializers import WatchlistItemSerializer
from ..services.watchlist_service import add_to_watchlist, remove_from_watchlist


class WatchlistView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(WatchlistItemSerializer(get_watchlist(request.user), many=True).data)

    def post(self, request):
        serializer = WatchlistItemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item, created = add_to_watchlist(request.user, serializer.validated_data['asset'])
        return Response(
            WatchlistItemSerializer(item).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class WatchlistItemView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, asset_id):
        remove_from_watchlist(request.user, asset_id)
        return Response(status=status.HTTP_204_NO_CONTENT)
