from django.urls import reverse
from rest_framework.test import APITestCase

from base.models import Asset


class AssetPaginationTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        Asset.objects.bulk_create(
            Asset(symbol=f"S{i:03}", name=f"Stock {i}") for i in reversed(range(101))
        )

    def test_default_size_and_order(self):
        page = self.client.get(reverse("assets")).data
        self.assertEqual(page["count"], 101)
        self.assertIsNone(page["previous"])
        self.assertEqual(page["next"], reverse("assets") + "?page=2")
        self.assertEqual(len(page["results"]), 50)
        self.assertEqual(page["results"][0]["symbol"], "S000")
        second = self.client.get(page["next"]).data
        self.assertEqual(second["results"][0]["symbol"], "S050")
        self.assertEqual(second["previous"], reverse("assets"))

    def test_page_size_is_capped(self):
        page = self.client.get(reverse("assets"), {"page_size": 500}).data
        self.assertEqual(len(page["results"]), 100)
        last = self.client.get(page["next"]).data
        self.assertEqual(len(last["results"]), 1)
        self.assertIsNone(last["next"])

    def test_count_and_links_respect_filters(self):
        Asset.objects.create(symbol="AAA", name="Other", asset_type="cryptocurrencies")
        page = self.client.get(reverse("assets"), {"asset_type": "stocks", "page_size": 1}).data
        self.assertEqual(page["count"], 101)
        second = self.client.get(page["next"]).data
        self.assertEqual([row["symbol"] for row in second["results"]], ["S001"])

    def test_out_of_range(self):
        self.assertEqual(self.client.get(reverse("assets"), {"page": 4}).status_code, 404)
