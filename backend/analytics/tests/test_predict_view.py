from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

import pandas as pd
from django.core.cache import cache
from django.test import TestCase, override_settings

from analytics.models import SarimaForecast
from base.models import PriceHistory


@override_settings(USE_MOCK_DATA_FETCHER=True)
class PredictViewTests(TestCase):
    url = "/api/analytics/predict/AAPL/"

    def setUp(self):
        cache.clear()

    def _seed_stored_forecast(self, symbol="AAPL", days=30):
        start = date.today() + timedelta(days=1)
        SarimaForecast.objects.bulk_create(
            SarimaForecast(
                symbol=symbol,
                forecast_date=start + timedelta(days=i),
                predicted_price=Decimal("100.0") + i,
                lower_bound=Decimal("99.0") + i,
                upper_bound=Decimal("101.0") + i,
            )
            for i in range(days)
        )

    def test_invalid_model_returns_400(self):
        response = self.client.get(self.url, {"model": "bogus"})
        self.assertEqual(response.status_code, 400)

    def test_sarima_serves_precomputed_forecast_without_fitting(self):
        self._seed_stored_forecast()
        with patch("analytics.views.sarima_forecast") as mock_fit:
            response = self.client.get(self.url, {"model": "sarima"})

        self.assertEqual(response.status_code, 200)
        mock_fit.assert_not_called()
        body = response.json()
        self.assertEqual(body["source"], "precomputed")
        self.assertEqual(len(body["forecast"]), 30)
        self.assertGreater(len(body["history"]), 0)
        first = body["forecast"][0]
        for key in ("date", "predicted", "lower", "upper"):
            self.assertIn(key, first)

    def test_sarima_falls_back_to_on_demand_fit(self):
        fake = [{"date": "2026-07-04", "predicted": 1.0, "lower": 0.9, "upper": 1.1}]
        with patch("analytics.views.sarima_forecast", return_value=fake) as mock_fit:
            response = self.client.get("/api/analytics/predict/ZZZZ/", {"model": "sarima"})

        self.assertEqual(response.status_code, 200)
        mock_fit.assert_called_once()
        body = response.json()
        self.assertEqual(body["source"], "on_demand")
        self.assertEqual(body["forecast"], fake)

    def test_sarima_fits_history_with_holiday_gaps(self):
        # Real exchange data skips holidays, so the dates have no fixed frequency.
        # The model is not mocked: statsmodels >= 0.15 raises on such an index.
        holidays = pd.to_datetime(["2025-02-17", "2025-05-26", "2025-07-04", "2025-11-27"])
        days = pd.bdate_range("2025-01-02", "2025-12-31").difference(holidays)
        PriceHistory.objects.bulk_create(
            PriceHistory(symbol="AAPL", date=day.date(), close=Decimal(100 + i % 7))
            for i, day in enumerate(days)
        )

        response = self.client.get(
            self.url, {"model": "sarima", "start": "2025-01-02", "end": "2025-12-31"}
        )

        self.assertEqual(response.status_code, 200, response.content)
        forecast = response.json()["forecast"]
        self.assertEqual(len(forecast), 30)
        self.assertEqual(forecast[0]["date"], "2026-01-01")

    def test_short_range_fits_on_longer_history_but_charts_only_the_range(self):
        end = date.today()
        start = end - timedelta(days=30)
        params = {"start": start.isoformat(), "end": end.isoformat()}

        for model in ("regression", "sarima"):
            with self.subTest(model=model):
                response = self.client.get(self.url, params | {"model": model})

                self.assertEqual(response.status_code, 200, response.content)
                body = response.json()
                # regression merges history and forecast, sarima keeps them apart
                history = body["history"] if model == "sarima" else body
                self.assertGreaterEqual(min(history), start.isoformat())

    def test_default_regression_returns_flat_dict(self):
        prediction = {"2026-07-04": 123.0, "2026-07-05": 124.0}
        with patch("analytics.views.predict_with_regression", return_value=prediction):
            response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        body = response.json()
        # flat {date: price} mapping: history merged with prediction, no nesting
        self.assertEqual(body["2026-07-04"], 123.0)
        self.assertNotIn("history", body)
        self.assertNotIn("forecast", body)
        self.assertTrue(all(isinstance(v, float) for v in body.values()))

    def test_regression_short_history_returns_400(self):
        with patch(
            "analytics.views.predict_with_regression",
            side_effect=ValueError("Not enough price history"),
        ):
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, 400)
