from datetime import date

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from base.selectors.bonds import get_bond

from ..serializers import BondCalculationSerializer
from ..services.bond_valuation import (
    bond_terms_from_asset,
    bond_terms_from_input,
    calculate_bond_value,
)


def _error(message, status=400):
    return Response({"error": message}, status=status)


@api_view(["POST"])
@permission_classes([AllowAny])
def calculateBondValue(request):
    """Calculate bond value assuming holding until maturity."""
    try:
        serializer = BondCalculationSerializer(data=request.data)
        if not serializer.is_valid():
            return _error(str(next(iter(serializer.errors.values()))[0]))
        data = serializer.validated_data

        if data.get("asset_id"):
            bond = get_bond(request.user, data["asset_id"])
            if bond is None:
                return _error("Bond not found", status=404)
            terms = bond_terms_from_asset(bond)
        else:
            terms = bond_terms_from_input(data)

        result = calculate_bond_value(
            terms,
            quantity=data["quantity"],
            purchase_date=data.get("purchase_date") or date.today(),
            projected_inflation=data.get("projected_inflation"),
        )
        if result is None:
            return _error("Failed to calculate bond value")
        return Response(result)
    except Exception as e:
        return _error(str(e))
