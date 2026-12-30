from rest_framework import generics
from rest_framework.permissions import IsAuthenticated

from ..models import Transactions
from ..serializers import TransactionSerializer
from ..services.transaction_service import create_transaction


class CreateTransaction(generics.ListCreateAPIView):
    serializer_class = TransactionSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Transactions.objects.filter(owner=self.request.user).order_by("-date", "-id")

    def perform_create(self, serializer):
        serializer.instance = create_transaction(self.request.user, serializer.validated_data)
