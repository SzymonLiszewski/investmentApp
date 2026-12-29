"""
Pins the current API responses before refactoring views and services.
External data is patched at the repository/converter level, so these tests
do not depend on which module calls it.
"""

from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from base.models import Asset
from portfolio.models import PortfolioSnapshot, Transactions, UserAsset

PRICES = "base.infrastructure.db.price_repository.PriceRepository"
CONVERT = "portfolio.services.currency_converter.CurrencyConverter.convert"
DAILY_RATES = "portfolio.services.currency_converter.CurrencyConverter.get_daily_rates"


class ApiTestCase(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="api", password="x")
        self.client.force_authenticate(self.user)

    def make_bond(self, **overrides):
        fields = {
            "symbol": "TOS0199",
            "name": "Bond",
            "asset_type": Asset.AssetType.BONDS,
            "bond_type": "TOS",
            "maturity_date": date(2099, 1, 1),
            "interest_rate_type": "fixed",
            "interest_rate": Decimal("5.00"),
            "face_value": Decimal("100.00"),
        }
        fields.update(overrides)
        return Asset.objects.create(**fields)


class CompositionResponseTests(ApiTestCase):
    def test_composition_of_one_position(self):
        # A bond with no purchase date is valued at face value
        bond = self.make_bond()
        UserAsset.objects.create(
            owner=self.user,
            ownedAsset=bond,
            quantity=Decimal("2"),
            average_purchase_price=Decimal("80"),
            currency="PLN",
        )

        response = self.client.get(reverse("portfolio_composition"))

        position = {
            "id": bond.id,
            "symbol": "TOS0199",
            "name": "Bond",
            "asset_type": "bonds",
            "quantity": 2.0,
            "current_value": 200.0,
            "average_purchase_price": 80.0,
            "total_cost": 160.0,
            "profit": 40.0,
            "profit_percentage": 25.0,
        }
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data,
            {
                "total_value": 200.0,
                "currency": "PLN",
                "assets": [position],
                "composition_by_type": {"bonds": {"value": 200.0, "percentage": 100.0}},
                "composition_by_asset": [{**position, "percentage": 100.0}],
            },
        )

    def test_cost_falls_back_to_transactions(self):
        bond = self.make_bond()
        UserAsset.objects.create(owner=self.user, ownedAsset=bond, quantity=Decimal("2"))
        Transactions.objects.create(
            owner=self.user,
            product=bond,
            quantity=Decimal("2"),
            price=Decimal("90"),
            date=date.today(),
        )

        response = self.client.get(reverse("portfolio_composition"))

        self.assertEqual(response.data["assets"][0]["total_cost"], 180.0)
        self.assertEqual(response.data["assets"][0]["average_purchase_price"], 90.0)

    def test_empty_portfolio(self):
        response = self.client.get(reverse("portfolio_composition"))

        self.assertEqual(response.data["total_value"], 0.0)
        self.assertEqual(response.data["composition_by_type"], {})
        self.assertEqual(response.data["composition_by_asset"], [])


@patch(
    "portfolio.services.calculators.StockCalculator.get_current_value",
    return_value=Decimal("50"),
)
class CompositionCurrencyTests(ApiTestCase):
    def position(self, currency="USD", average="10", quantity="2"):
        stock = Asset.objects.create(
            symbol="TEST.WA", name="Test", asset_type=Asset.AssetType.STOCKS
        )
        UserAsset.objects.create(
            owner=self.user,
            ownedAsset=stock,
            quantity=Decimal(quantity),
            average_purchase_price=Decimal(average) if average else None,
            currency=currency if average else None,
        )
        return stock

    def get_position(self, converted):
        def convert(_amount, from_currency, to_currency):
            return converted(_amount, from_currency, to_currency)

        with patch(CONVERT, side_effect=convert):
            response = self.client.get(reverse("portfolio_composition"))
        return response.data["assets"][0]

    def test_stored_cost_is_converted(self, _price):
        self.position(currency="USD")

        row = self.get_position(lambda amount, *_: amount * 4)

        self.assertEqual((row["total_cost"], row["average_purchase_price"]), (80.0, 40.0))

    def test_failed_conversion_falls_back_to_transactions(self, _price):
        stock = self.position(currency="USD")
        Transactions.objects.create(
            owner=self.user,
            product=stock,
            quantity=Decimal("2"),
            price=Decimal("15"),
            date=date(2026, 1, 1),
            currency="PLN",
        )

        row = self.get_position(lambda amount, source, _: None if source == "USD" else amount)

        self.assertEqual((row["total_cost"], row["average_purchase_price"]), (30.0, 15.0))

    def test_cost_without_exchange_rate_is_not_shown(self, _price):
        self.position(currency="USD")

        row = self.get_position(lambda amount, source, _: None if source == "USD" else amount)

        self.assertEqual(
            (row["total_cost"], row["average_purchase_price"], row["profit"]),
            (None, None, None),
        )


class CompositionBondCurrencyTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        # Valued at face value: 200 PLN
        UserAsset.objects.create(
            owner=self.user,
            ownedAsset=self.make_bond(),
            quantity=Decimal("2"),
            average_purchase_price=Decimal("80"),
            currency="PLN",
        )

    def get_composition(self, convert):
        with patch(CONVERT, side_effect=convert):
            return self.client.get(reverse("portfolio_composition"), {"currency": "USD"}).data

    def test_bond_value_is_converted_from_pln(self):
        data = self.get_composition(lambda amount, *_: amount / 4)

        row = data["assets"][0]
        self.assertEqual(
            (data["total_value"], row["current_value"], row["total_cost"], row["profit"]),
            (50.0, 50.0, 40.0, 10.0),
        )

    def test_bond_without_exchange_rate_is_left_out(self):
        data = self.get_composition(lambda *_: None)

        self.assertEqual((data["total_value"], data["assets"]), (0.0, []))


class SnapshotEndpointTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.days = [date.today() - timedelta(days=n) for n in (4, 3, 2, 1)]
        for day, value in zip(self.days, (100, 110, 99, 120), strict=True):
            PortfolioSnapshot.objects.create(
                user=self.user,
                date=day,
                currency="USD",
                total_value=Decimal(value),
                total_invested=Decimal("100"),
            )

    def test_value_history(self):
        response = self.client.get(reverse("portfolio_value_history"), {"currency": "USD"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 4)
        self.assertEqual(
            response.data[0],
            {
                "date": self.days[0].isoformat(),
                "total_value": 100.0,
                "total_invested": 100.0,
                "currency": "USD",
            },
        )

    def test_invalid_date_is_rejected(self):
        for name in ("portfolio_value_history", "portfolio_indicators"):
            response = self.client.get(reverse(name), {"start_date": "nope"})

            self.assertEqual(response.status_code, 400, name)
            self.assertIn("error", response.json())

    def test_indicators(self):
        benchmark = dict(zip(self.days, map(Decimal, (1000, 1010, 1005, 1020)), strict=True))
        with patch(f"{PRICES}.get_price_history", return_value=benchmark):
            response = self.client.get(reverse("portfolio_indicators"), {"currency": "USD"})

        data = response.json()
        self.assertEqual(sorted(data), ["alpha", "benchmark_profit", "sharpe", "sortino"])
        self.assertAlmostEqual(data["sharpe"], 7.0952, places=3)
        self.assertEqual(data["sortino"], -100)  # one losing day: no deviation
        self.assertAlmostEqual(data["alpha"], 0.18, places=6)
        self.assertAlmostEqual(data["benchmark_profit"], 2.0, places=6)

    def test_indicators_without_snapshots(self):
        response = self.client.get(reverse("portfolio_indicators"), {"currency": "EUR"})

        self.assertEqual(response.json(), {"sharpe": -100, "sortino": -100, "alpha": -100})


@override_settings(USE_MOCK_DATA_FETCHER=True)
class ValueHistoryRefreshTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.day = date.today() - timedelta(days=2)
        stock = Asset.objects.create(
            symbol="TEST.WA", name="Test", asset_type=Asset.AssetType.STOCKS
        )
        Transactions.objects.create(
            owner=self.user,
            product=stock,
            quantity=Decimal("1"),
            price=Decimal("100"),
            date=self.day,
            currency="PLN",
        )

    def refresh(self, currency):
        return self.client.post(
            reverse("portfolio_value_history_refresh"), {"currency": currency}, format="json"
        )

    def test_builds_history_in_a_new_currency(self):
        response = self.refresh("USD")

        self.assertEqual((response.status_code, response.data), (200, {"missing_days": 0}))
        history = self.client.get(reverse("portfolio_value_history"), {"currency": "USD"}).data
        self.assertEqual(len(history), 3)

    def test_complete_history_is_not_rebuilt(self):
        self.refresh("USD")

        with patch(
            "portfolio.services.portfolio_snapshots.PortfolioSnapshotService"
            ".build_snapshots_for_user"
        ) as build:
            self.refresh("USD")

        build.assert_not_called()

    def test_reports_days_without_exchange_rate(self):
        with patch(DAILY_RATES, return_value={}):
            response = self.refresh("USD")

        self.assertEqual(response.data, {"missing_days": 3})
        self.assertFalse(PortfolioSnapshot.objects.exists())

    def test_indicators_without_exchange_rate_have_no_data(self):
        self.refresh("PLN")

        with patch(DAILY_RATES, return_value={}):
            response = self.client.get(reverse("portfolio_indicators"), {"currency": "PLN"})

        self.assertEqual(response.json(), {"sharpe": -100, "sortino": -100, "alpha": -100})

    def test_user_without_transactions_misses_nothing(self):
        self.client.force_authenticate(User.objects.create_user(username="new", password="x"))

        self.assertEqual(self.refresh("USD").data, {"missing_days": 0})

    def test_unknown_currency_and_anonymous_user_are_rejected(self):
        self.assertEqual(self.refresh("XXX").status_code, 400)

        self.client.force_authenticate(None)
        self.assertEqual(self.refresh("USD").status_code, 401)


class BondCalculateResponseTests(ApiTestCase):
    def calculate(self, **data):
        return self.client.post(reverse("bonds_calculate"), data, format="json")

    def test_bought_today_is_worth_face_value(self):
        bond = self.make_bond()

        response = self.calculate(asset_id=bond.id, quantity=10)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data,
            {
                "current_value": 1000.0,
                "interest_rate": 5.0,
                "interest_accrued": 0.0,
                "face_value_total": 1000.0,
                "quantity": 10.0,
            },
        )

    def test_interest_accrues_from_purchase_date(self):
        purchased = date.today() - timedelta(days=73)

        response = self.calculate(
            quantity=10,
            purchase_date=purchased.isoformat(),
            maturity_date="2099-01-01",
            interest_rate=5,
        )

        # 1000 * 5% * 73 / 365
        self.assertEqual(response.data["interest_accrued"], 10.0)

    def test_errors(self):
        cases = [
            ({}, 400, "Quantity is required"),
            (
                {"quantity": 1, "purchase_date": "x"},
                400,
                "Invalid purchase_date format. Use YYYY-MM-DD",
            ),
            ({"quantity": 1}, 400, "maturity_date is required when asset_id is not provided"),
            (
                {"quantity": 1, "maturity_date": "x"},
                400,
                "Invalid maturity_date format. Use YYYY-MM-DD",
            ),
            ({"quantity": 1, "asset_id": 999}, 404, "Bond not found"),
        ]
        for data, status, message in cases:
            response = self.calculate(**data)

            self.assertEqual(response.status_code, status, data)
            self.assertEqual(response.data, {"error": message}, data)


class BondDataResponseTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        # Staff, so these stay valid once writing economic data is restricted
        self.user.is_staff = True
        self.user.save()

    def test_series(self):
        bond = self.make_bond()
        expected = [
            {
                "id": bond.id,
                "symbol": "TOS0199",
                "name": "Bond",
                "bond_type": "TOS",
                "bond_series": bond.bond_series,
                "maturity_date": "2099-01-01",
                "interest_rate_type": "fixed",
                "interest_rate": 5.0,
                "wibor_margin": None,
                "inflation_margin": None,
                "base_interest_rate": None,
                "face_value": 100.0,
            }
        ]

        self.assertEqual(self.client.get(reverse("bonds_series")).data, expected)
        self.assertEqual(
            self.client.get(reverse("bonds_series_by_type", args=["TOS"])).data, expected
        )
        self.assertEqual(self.client.get(reverse("bonds_series_by_type", args=["EDO"])).data, [])

    def test_economic_data_write_and_read(self):
        url = reverse("economic_data")
        payload = {
            "date": "2026-01-15",
            "wibor_3m": 5.5,
            "wibor_6m": 5.6,
            "inflation_cpi": 3.1,
        }
        self.assertEqual(self.client.get(url).status_code, 404)

        created = self.client.post(url, payload, format="json")
        updated = self.client.post(url, payload, format="json")

        self.assertEqual((created.status_code, updated.status_code), (201, 200))
        self.assertEqual(created.data, {**payload, "created": True})
        self.assertEqual(self.client.get(url).data, payload)
        self.assertEqual(self.client.get(reverse("economic_data_history")).data, [payload])
        self.assertEqual(
            self.client.get(reverse("economic_data_history"), {"start_date": "2026-02-01"}).data,
            [],
        )

    def test_only_staff_can_write_economic_data(self):
        url = reverse("economic_data")
        payload = {
            "date": "2026-01-15",
            "wibor_3m": 1,
            "wibor_6m": 1,
            "inflation_cpi": 1,
        }
        self.user.is_staff = False
        self.user.save()

        as_user = self.client.post(url, payload, format="json")
        self.client.force_authenticate(None)
        as_anonymous = self.client.post(url, payload, format="json")

        self.assertEqual((as_user.status_code, as_anonymous.status_code), (403, 401))
        # Nothing was written, and reading stays public
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_economic_data_validation(self):
        response = self.client.post(reverse("economic_data"), {}, format="json")
        self.assertEqual(response.status_code, 400)

        response = self.client.get(reverse("economic_data_history"), {"end_date": "x"})
        self.assertEqual(response.data, {"error": "Invalid end_date format. Use YYYY-MM-DD"})


class CreateTransactionPriceTests(ApiTestCase):
    def _post_without_price(self, rates):
        Asset.objects.create(symbol="AAPL", name="Apple", asset_type=Asset.AssetType.STOCKS)
        history = {date(2026, 1, 15): Decimal("10")}

        with (
            patch(f"{PRICES}.get_price_history", return_value=history),
            patch(DAILY_RATES, return_value=rates),
            patch("portfolio.services.transaction_service.PortfolioSnapshotService"),
        ):
            response = self.client.post(
                reverse("transactions"),
                {
                    "symbol": "AAPL",
                    "asset_type": "stocks",
                    "transactionType": "B",
                    "quantity": "1",
                    "date": "2026-01-15",
                },
                format="json",
            )

        self.assertEqual(response.status_code, 201)
        saved = Transactions.objects.get()
        return saved.price, saved.currency

    def test_missing_price_is_converted_at_the_trade_date_rate(self):
        saved = self._post_without_price({date(2026, 1, 15): Decimal("4")})

        self.assertEqual(saved, (Decimal("40"), "PLN"))

    def test_price_without_exchange_rate_keeps_its_currency(self):
        saved = self._post_without_price({})

        self.assertEqual(saved, (Decimal("10"), "USD"))

    def test_missing_price_without_quotes_is_rejected(self):
        Asset.objects.create(symbol="AAPL", name="Apple", asset_type=Asset.AssetType.STOCKS)

        with patch(f"{PRICES}.get_price_history", return_value={}):
            response = self.client.post(
                reverse("transactions"),
                {
                    "symbol": "AAPL",
                    "asset_type": "stocks",
                    "quantity": "1",
                    "date": "2026-01-15",
                },
                format="json",
            )

        self.assertEqual(response.status_code, 400)
        self.assertIn("price", response.data)
        self.assertFalse(Transactions.objects.exists())


class CreateBondTransactionPriceTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.bond = self.make_bond()  # 5% a year, capitalized annually

    def post(self, side, day, **data):
        response = self.client.post(
            reverse("transactions"),
            {
                "product": self.bond.id,
                "transactionType": side,
                "quantity": "1",
                "date": day,
                **data,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        saved = Transactions.objects.latest("id")
        return saved.price, saved.currency

    def test_buy_without_price_uses_face_value(self):
        for empty in ({}, {"price": None}, {"price": "0"}):
            with self.subTest(empty):
                self.assertEqual(self.post("B", "2025-01-10", **empty), (Decimal("100"), "PLN"))

        position = UserAsset.objects.get()
        self.assertEqual(position.average_purchase_price, Decimal("100"))

    def test_sell_without_price_adds_interest_until_the_sale(self):
        self.post("B", "2024-01-10", quantity="2")

        # Two years: 100 * 1.05 * 1.05
        self.assertEqual(self.post("S", "2026-01-10"), (Decimal("110.25"), "PLN"))

    def test_given_price_is_kept(self):
        self.assertEqual(self.post("B", "2025-01-10", price="99.9")[0], Decimal("99.9"))


@patch("portfolio.services.transaction_service.PortfolioSnapshotService")
class CreateTransactionAssetTests(ApiTestCase):
    def post(self, **data):
        return self.client.post(
            reverse("transactions"),
            {
                "transactionType": "B",
                "quantity": "1",
                "price": "100",
                **data,
            },
            format="json",
        )

    def test_new_bond_is_created_from_request(self, _snapshots):
        response = self.post(
            name="EDO1234",
            asset_type="bonds",
            bond_type="EDO",
            maturity_date="2099-01-01",
            interest_rate_type="fixed",
            interest_rate="6.50",
            face_value="100",
            date="2026-01-15",
        )

        self.assertEqual(response.status_code, 201)
        bond = Asset.objects.get()
        self.assertEqual(
            (bond.name, bond.bond_type, bond.maturity_date, bond.interest_rate),
            ("EDO1234", "EDO", date(2099, 1, 1), Decimal("6.50")),
        )

    def test_product_id_without_date(self, _snapshots):
        bond = self.make_bond()

        response = self.post(product=bond.id)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["product"], bond.id)
        # Current behaviour: the model default, not today
        self.assertEqual(response.data["date"], "2024-01-01")

    def test_missing_asset_is_rejected(self, _snapshots):
        response = self.post(date="2026-01-15")

        self.assertEqual(response.status_code, 400)
        self.assertIn("product", response.data)
        self.assertEqual(Transactions.objects.count(), 0)
