from unittest.mock import patch

import pandas as pd
from django.test import SimpleTestCase

from base.infrastructure.providers.mock_fetchers import MockStockDataFetcher
from base.infrastructure.providers.yfinance_fetchers import YfinanceStockDataFetcher


class TechnicalIndicatorsVolumeTests(SimpleTestCase):
    def test_yfinance_returns_volume_of_the_last_session(self):
        history = pd.DataFrame(
            {
                "Close": [100.0 + i % 7 for i in range(250)],
                "Volume": [1_000 + i for i in range(250)],
            }
        )
        with patch("base.infrastructure.providers.yfinance_fetchers.yf.Ticker") as ticker:
            ticker.return_value.history.return_value = history
            data = YfinanceStockDataFetcher().get_technical_indicators("AAPL")

        self.assertEqual(data["Volume"], 1_249)

    def test_mock_returns_volume(self):
        data = MockStockDataFetcher().get_technical_indicators("AAPL")

        self.assertGreater(data["Volume"], 0)
