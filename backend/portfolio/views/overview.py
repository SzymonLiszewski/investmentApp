from datetime import date, timedelta

from django.http import JsonResponse
from rest_framework.response import Response
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated

from ..services.asset_manager import AssetManager
from ..services.portfolio_snapshots import refresh_today_snapshot
from ..selectors import get_portfolio_snapshots
from ..services.portfolio_analysis import get_portfolio_indicators
from ..utils import parse_date


def _parse_date_range(params):
    """Return (start, end, error); defaults to the last year, never past today."""
    today = date.today()
    start_date, start_error = parse_date(
        params.get('start_date'), today - timedelta(days=365), 'start_date'
    )
    end_date, end_error = parse_date(params.get('end_date'), today, 'end_date')
    return start_date, min(end_date, today), start_error or end_error


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def getUserAssetComposition(request):
    """Get user's portfolio composition with current values and percentages."""
    currency = request.query_params.get('currency', 'PLN')
    asset_manager = AssetManager(default_currency=currency)
    composition = asset_manager.get_portfolio_composition(
        user=request.user, target_currency=currency
    )
    return Response(composition)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def indicatorsView(request):
    """Return portfolio risk indicators (Sharpe, Sortino, Alpha) from snapshots and benchmark."""
    currency = request.query_params.get('currency', 'PLN')
    start_date, end_date, error = _parse_date_range(request.query_params)
    if error:
        return JsonResponse({'error': error}, status=400)
    return JsonResponse(
        get_portfolio_indicators(request.user, currency, start_date, end_date)
    )


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def valueHistoryView(request):
    """Return the daily portfolio-value history based on pre-computed snapshots."""
    currency = request.query_params.get('currency', 'PLN')
    start_date, end_date, error = _parse_date_range(request.query_params)
    if error:
        return Response({'error': error}, status=400)

    if request.query_params.get('refresh_today', 'false').lower() == 'true':
        refresh_today_snapshot(request.user, currency)

    snapshots = get_portfolio_snapshots(
        request.user, currency, start_date, end_date
    )
    data = [
        {
            'date': snap.date.isoformat(),
            'total_value': float(snap.total_value),
            'total_invested': float(snap.total_invested),
            'currency': snap.currency,
        }
        for snap in snapshots
    ]
    return Response(data)
