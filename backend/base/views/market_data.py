from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from base.infrastructure.db import AssetRepository, PriceRepository
from base.market import public_market_data
from base.services import get_default_stock_fetcher
from base.services.stock_data_service import get_stock_data


@api_view(["GET"])
@permission_classes([AllowAny])
@public_market_data(chart=True)
def stockDataView(request, ticker, start_date, end_date):
    repo = PriceRepository()
    fetcher = get_default_stock_fetcher()
    prices = repo.get_price_history(ticker, start_date, end_date, fetcher)
    data = {d.isoformat(): float(v) for d, v in prices.items()}
    return Response(data)


@api_view(["GET"])
@permission_classes([AllowAny])
@public_market_data()
def basicInfoView(request, ticker):
    repo = AssetRepository()
    fetcher = get_default_stock_fetcher()
    data = repo.get_basic_info(ticker, fetcher)
    return Response(data)


@api_view(["GET"])
@permission_classes([AllowAny])
@public_market_data()
def fundamentalAnalysisView(request, ticker):
    fetcher = get_default_stock_fetcher()
    data = get_stock_data(ticker, "fundamental_analysis", fetcher)
    return Response(data)


@api_view(["GET"])
@permission_classes([AllowAny])
@public_market_data()
def technicalAnalysisView(request, ticker):
    fetcher = get_default_stock_fetcher()
    data = get_stock_data(ticker, "technical_indicators", fetcher)
    return Response(data)
