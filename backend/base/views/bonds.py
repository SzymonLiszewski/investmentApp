from datetime import datetime

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from ..permissions import IsAdminOrReadOnly
from ..selectors.bonds import get_bond_series
from ..selectors.economic_data import get_economic_data_history, get_latest_economic_data
from ..serializers import BondSeriesSerializer, EconomicDataSerializer
from ..services.economic_data_service import save_economic_data


@api_view(["GET"])
@permission_classes([AllowAny])
def getBondSeries(request):
    bonds = get_bond_series(request.user, request.query_params.get("bond_type"))
    return Response(BondSeriesSerializer(bonds, many=True).data)


@api_view(["GET"])
@permission_classes([AllowAny])
def getBondSeriesByType(request, bond_type):
    bonds = get_bond_series(request.user, bond_type)
    return Response(BondSeriesSerializer(bonds, many=True).data)


@api_view(["GET", "POST"])
@permission_classes([IsAdminOrReadOnly])
def getEconomicData(request):
    if request.method == "GET":
        latest = get_latest_economic_data()
        if not latest:
            return Response({"error": "No economic data available"}, status=404)
        return Response(EconomicDataSerializer(latest).data)
    elif request.method == "POST":
        try:
            date_str = request.data.get("date")
            wibor_3m = request.data.get("wibor_3m")
            wibor_6m = request.data.get("wibor_6m")
            inflation_cpi = request.data.get("inflation_cpi")
            if not all(
                [date_str, wibor_3m is not None, wibor_6m is not None, inflation_cpi is not None]
            ):
                return Response(
                    {"error": "All fields are required: date, wibor_3m, wibor_6m, inflation_cpi"},
                    status=400,
                )
            try:
                date_obj = datetime.strptime(date_str, "%Y-%m-%d").date()
            except ValueError:
                return Response({"error": "Invalid date format. Use YYYY-MM-DD"}, status=400)
            economic_data, created = save_economic_data(date_obj, wibor_3m, wibor_6m, inflation_cpi)
            return Response(
                {**EconomicDataSerializer(economic_data).data, "created": created},
                status=201 if created else 200,
            )
        except Exception as e:
            return Response({"error": str(e)}, status=400)


@api_view(["GET"])
@permission_classes([AllowAny])
def getEconomicDataHistory(request):
    limit = min(int(request.query_params.get("limit", 50)), 200)
    start_date_str = request.query_params.get("start_date")
    end_date_str = request.query_params.get("end_date")
    start_date = end_date = None
    if start_date_str:
        try:
            start_date = datetime.strptime(start_date_str, "%Y-%m-%d").date()
        except ValueError:
            return Response({"error": "Invalid start_date format. Use YYYY-MM-DD"}, status=400)
    if end_date_str:
        try:
            end_date = datetime.strptime(end_date_str, "%Y-%m-%d").date()
        except ValueError:
            return Response({"error": "Invalid end_date format. Use YYYY-MM-DD"}, status=400)
    history = get_economic_data_history(start_date, end_date, limit)
    return Response(EconomicDataSerializer(history, many=True).data)
