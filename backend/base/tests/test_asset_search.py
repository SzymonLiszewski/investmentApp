from rest_framework.test import APITestCase

from base.models import Asset


class AssetSearchTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        Asset.objects.bulk_create(
            [
                Asset(symbol="AAPB", name="GraniteShares 2x Long AAPL Daily ETF"),
                Asset(symbol="AAPL", name="Apple Inc. - Common Stock"),
                Asset(symbol="AAPLX", name="Prefix Corp"),
                Asset(symbol="ZZZ", name="AAPL Tracker"),
                Asset(symbol="AAPL-USD", name="Tokenized Apple", asset_type="cryptocurrencies"),
                Asset(symbol="AAPLB", name="Apple bond", asset_type="bonds"),
            ]
        )

    def search(self, **params):
        return self.client.get("/api/assets/search/", params)

    def test_best_matches_come_first(self):
        response = self.search(q="aapl", asset_type="stocks")
        self.assertEqual(
            [asset["symbol"] for asset in response.data],
            ["AAPL", "AAPLX", "ZZZ", "AAPB"],
        )

    def test_limit_keeps_the_best_match(self):
        response = self.search(q="aapl", asset_type="stocks", limit=1)
        self.assertEqual([asset["symbol"] for asset in response.data], ["AAPL"])

    def test_without_asset_type_searches_everything(self):
        self.assertEqual(len(self.search(q="aapl").data), 6)

    def test_too_short_query_is_rejected(self):
        self.assertEqual(self.search(q="a").status_code, 400)
