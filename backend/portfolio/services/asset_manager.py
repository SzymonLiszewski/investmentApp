"""
Asset manager for portfolio analysis and composition.
"""

import logging
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any

from django.contrib.auth.models import User

from base.models import Asset
from base.services import get_default_crypto_fetcher, get_default_stock_fetcher
from portfolio.models import Transactions, UserAsset

from .bond_valuation import bond_terms_from_asset
from .calculators import AssetCalculator, BondCalculator, CryptoCalculator, StockCalculator
from .currency_converter import CurrencyConverter, MissingFxRateError

logger = logging.getLogger(__name__)


def _rounded(value: Decimal | None, places: int) -> float | None:
    return float(round(value, places)) if value is not None else None


class AssetManager:
    """
    Manager for analyzing and computing portfolio composition.
    """

    def __init__(self, default_currency: str = "USD"):
        """
        Initialize the asset manager with default calculators.

        Args:
            default_currency: Default currency for portfolio calculations (e.g., 'USD', 'PLN')
        """
        self.default_currency = default_currency

        # Initialize data fetchers
        self.stock_data_fetcher = get_default_stock_fetcher()
        self.crypto_data_fetcher = get_default_crypto_fetcher()

        # Initialize currency converter
        self.currency_converter = CurrencyConverter()

        # Initialize calculators
        self.calculators: dict[str, AssetCalculator] = {
            "stocks": StockCalculator(self.stock_data_fetcher, self.currency_converter),
            "bonds": BondCalculator(),
            "cryptocurrencies": CryptoCalculator(self.crypto_data_fetcher, self.currency_converter),
        }

    def _get_cost_basis(
        self,
        user: User,
        asset: "Asset",
        current_quantity: Decimal,
        *,
        as_of_date: date | None = None,
    ) -> Decimal | None:
        """
        Compute cost basis (total cost of current position) from transactions.
        Uses average-cost method: on SELL, cost is reduced proportionally to quantity.
        Transaction amounts in non-native currency are converted to asset native currency.

        Args:
            as_of_date: When set, only transactions on or before this date are included.

        Returns:
            Total cost in asset's native currency, or None if there are no transactions
            or an exchange rate is missing.
        """
        native_currency = self._get_native_currency(asset)
        q = Transactions.objects.filter(owner=user, product=asset)
        if as_of_date is not None:
            q = q.filter(date__lte=as_of_date)
        txs = q.order_by("date", "id")
        qty = Decimal("0")
        cost = Decimal("0")
        for tx in txs:
            qty_tx = tx.quantity
            price_tx = tx.price if tx.price else Decimal("0")
            amount = qty_tx * price_tx
            tx_currency = getattr(tx, "currency", None) or native_currency
            if tx_currency != native_currency and amount > 0:
                converted = self.currency_converter.convert(amount, tx_currency, native_currency)
                if converted is None:
                    return None
                amount = converted
            if tx.transactionType == "B":  # BUY
                cost += amount
                qty += qty_tx
            else:  # SELL
                if qty <= 0:
                    continue
                qty_after = qty - qty_tx
                if qty_after < 0:
                    qty_after = Decimal("0")
                if qty > 0:
                    cost = cost * (qty_after / qty)
                qty = qty_after
        if qty <= 0:
            return None
        if current_quantity <= 0:
            return None
        if qty != current_quantity:
            cost = cost * (current_quantity / qty) if qty > 0 else Decimal("0")
        return cost

    def get_portfolio_composition(
        self, user: User, target_currency: str | None = None
    ) -> dict[str, Any]:
        """
        Get the composition of a user's portfolio.

        Args:
            user: Django User object
            target_currency: Currency to use for portfolio values (e.g., 'USD', 'PLN').
                           If None, uses the default currency.

        Returns:
            Dictionary containing:
                - 'total_value': Total portfolio value in target currency
                - 'currency': Currency used for values
                - 'assets': List of assets with their current values
                - 'composition_by_type': Breakdown by asset type
                - 'composition_by_asset': Breakdown by individual asset (incl. cost & profit)
        """
        currency = target_currency or self.default_currency
        user_assets = UserAsset.objects.filter(owner=user).select_related("ownedAsset")

        positions: list[dict[str, Any]] = []
        total_value = Decimal("0")
        value_by_type: dict[str, Decimal] = {}

        for user_asset in user_assets:
            current_value = self._current_value(user, user_asset, currency)
            if current_value is None:
                # Assets without a calculator or a price are left out
                continue
            asset_type = user_asset.ownedAsset.asset_type
            total_value += current_value
            value_by_type[asset_type] = value_by_type.get(asset_type, Decimal("0")) + current_value
            positions.append(self._describe_position(user, user_asset, current_value, currency))

        return {
            "total_value": float(total_value),
            "currency": currency,
            "assets": positions,
            "composition_by_type": self._shares_by_type(value_by_type, total_value),
            "composition_by_asset": self._shares_by_asset(positions, total_value),
        }

    def _current_value(self, user: User, user_asset: UserAsset, currency: str) -> Decimal | None:
        """Current value of a position in *currency*, or None if it cannot be valued."""
        asset = user_asset.ownedAsset
        calculator = self._get_calculator_for_asset_type(asset.asset_type)
        if calculator is None:
            return None

        asset_data = {
            "symbol": asset.symbol,
            "quantity": user_asset.quantity,
            "name": asset.name,
            "asset_type": asset.asset_type,
        }
        if asset.asset_type == "bonds":
            first_transaction = (
                Transactions.objects.filter(owner=user, product=asset)
                .order_by("date", "id")
                .first()
            )
            asset_data.update(bond_terms_from_asset(asset))
            asset_data["purchase_date"] = first_transaction.date if first_transaction else None
        value = calculator.get_current_value(asset_data, currency)
        if value is not None and asset.asset_type == "bonds":
            # BondCalculator ignores the target currency and always returns PLN
            value = self._convert(value, "PLN", currency)
        return value

    def _describe_position(
        self, user: User, user_asset: UserAsset, current_value: Decimal, currency: str
    ) -> dict[str, Any]:
        """One row of the composition: value, cost and profit in *currency*."""
        asset = user_asset.ownedAsset
        total_cost, average_price = self._position_cost(user, user_asset, currency)
        profit = current_value - total_cost if total_cost is not None else None
        profit_percentage = profit / total_cost * 100 if total_cost and total_cost > 0 else None
        return {
            "id": asset.id,
            "symbol": asset.symbol,
            "name": asset.name,
            "asset_type": asset.asset_type,
            "quantity": float(user_asset.quantity),
            "current_value": float(current_value),
            "average_purchase_price": _rounded(average_price, 4),
            "total_cost": _rounded(total_cost, 2),
            "profit": _rounded(profit, 2),
            "profit_percentage": _rounded(profit_percentage, 2),
        }

    def _position_cost(
        self, user: User, user_asset: UserAsset, currency: str
    ) -> tuple[Decimal | None, Decimal | None]:
        """
        Return (total cost, average price) of a position in *currency*, from the
        stored average or, failing that, from the transactions.
        """
        asset = user_asset.ownedAsset
        quantity = user_asset.quantity

        if quantity > 0 and user_asset.average_purchase_price is not None and user_asset.currency:
            total = self._convert(
                user_asset.average_purchase_price * quantity, user_asset.currency, currency
            )
            if total is not None:
                return total, total / quantity

        cost_basis = self._get_cost_basis(user, asset, quantity)
        if cost_basis is None or cost_basis <= 0:
            return None, None
        total = self._convert(cost_basis, self._get_native_currency(asset), currency)
        if total is None or not quantity:
            return total, None
        return total, total / quantity

    def _convert(self, amount: Decimal, from_currency: str, to_currency: str) -> Decimal | None:
        if from_currency == to_currency:
            return amount
        return self.currency_converter.convert(amount, from_currency, to_currency)

    @staticmethod
    def _shares_by_type(
        value_by_type: dict[str, Decimal], total_value: Decimal
    ) -> dict[str, dict[str, float]]:
        if total_value <= 0:
            return {}
        return {
            asset_type: {
                "value": float(value),
                "percentage": float(value / total_value * 100),
            }
            for asset_type, value in value_by_type.items()
        }

    @staticmethod
    def _shares_by_asset(
        positions: list[dict[str, Any]], total_value: Decimal
    ) -> list[dict[str, Any]]:
        if total_value <= 0:
            return []
        return [
            {
                **position,
                "percentage": float(Decimal(str(position["current_value"])) / total_value * 100),
            }
            for position in positions
        ]

    # ---- Generic position valuation (used by SnapshotService & others) ----

    def value_positions(
        self,
        positions: list[dict[str, Any]],
        get_price: Callable[[str], Decimal | None],
        valuation_date: date | None = None,
        target_currency: str | None = None,
        convert: Callable[[Decimal, str, str], Decimal | None] | None = None,
    ) -> Decimal:
        """
        Calculate the total value of a list of positions.

        This is the single source of truth for "how to value a portfolio"
        regardless of *where* prices come from (live fetcher, historical
        cache, test stub, etc.).

        Args:
            positions: List of dicts, each containing:
                - 'asset': an Asset model instance
                - 'quantity': number (int / float / Decimal)
                - 'purchase_date' (optional): earliest BUY date,
                  used for bond interest-accrual calculations.
            get_price: Callable that receives a ticker symbol and returns
                       the unit price (Decimal / float) or ``None`` when
                       the price is unavailable.
            valuation_date: Date at which the portfolio is valued.
                            Defaults to date.today().  Passed through
                            to BondCalculator for interest accrual.
            target_currency: Currency to express the total value in
                (e.g. 'PLN', 'USD').  When set, each position is
                converted from its native currency to *target_currency*.
                ``None`` means no conversion (backward-compatible).
            convert: Callable (amount, from, to) used for the conversion, e.g. at
                the rate of a past day. Defaults to the current rate.

        Returns:
            Total portfolio value as Decimal.

        Raises:
            MissingFxRateError: a position cannot be converted.
        """
        total = Decimal("0")
        val_date = valuation_date or date.today()
        convert = convert or self.currency_converter.convert

        for pos in positions:
            asset = pos["asset"]
            quantity = pos["quantity"]
            if quantity <= 0:
                continue

            qty_dec = Decimal(str(quantity))
            asset_type = asset.asset_type
            position_value = Decimal("0")

            if asset_type in ("stocks", "cryptocurrencies") and asset.symbol:
                price = get_price(asset.symbol)
                if price is not None:
                    if not isinstance(price, Decimal):
                        price = Decimal(str(price))
                    position_value = price * qty_dec

            elif asset_type == "bonds":
                position_value = self._value_bond_position(
                    asset,
                    qty_dec,
                    pos.get("purchase_date"),
                    val_date,
                )

            # Convert to target currency when requested
            if position_value > 0 and target_currency:
                native_currency = self._get_native_currency(asset)
                if native_currency != target_currency:
                    converted = convert(
                        position_value,
                        native_currency,
                        target_currency,
                    )
                    if converted is None:
                        raise MissingFxRateError(
                            f"No {native_currency}/{target_currency} rate on {val_date}"
                        )
                    position_value = converted

            total += position_value

        return total

    def _value_bond_position(
        self,
        asset: "Asset",
        quantity: Decimal,
        purchase_date: date | None,
        valuation_date: date,
    ) -> Decimal:
        """
        Value a single bond position using ``BondCalculator``.

        Falls back to face_value x quantity when the calculator
        cannot determine a value (missing economic data, etc.).
        """
        face_value = asset.face_value or Decimal("100")
        if not isinstance(face_value, Decimal):
            face_value = Decimal(str(face_value))
        fallback = face_value * quantity

        calculator = self._get_calculator_for_asset_type("bonds")
        if calculator is None:
            return fallback

        asset_data = {
            "face_value": face_value,
            "quantity": quantity,
            "maturity_date": asset.maturity_date,
            "bond_type": asset.bond_type,
            "interest_rate_type": asset.interest_rate_type,
            "interest_rate": asset.interest_rate,
            "wibor_margin": asset.wibor_margin,
            "inflation_margin": asset.inflation_margin,
            "base_interest_rate": asset.base_interest_rate,
            "wibor_type": "3M",
            "purchase_date": purchase_date,
        }

        value = calculator.get_current_value(
            asset_data,
            valuation_date=valuation_date,
        )
        return value if value is not None else fallback

    # ---- Native currency inference ----

    def _get_native_currency(self, asset: "Asset") -> str:
        """
        Determine the native (trading) currency of an asset.

        - Bonds: always PLN (Polish Treasury Bonds).
        - Crypto: always USD (prices fetched as ``<SYM>-USD``).
        - Stocks: inferred from the exchange suffix of the symbol.
        """
        asset_type = asset.asset_type
        if asset_type == "bonds":
            return "PLN"
        if asset_type == "cryptocurrencies":
            return "USD"
        if asset_type == "stocks" and asset.symbol:
            return self._infer_stock_currency(asset.symbol)
        return "USD"

    @staticmethod
    def _infer_stock_currency(symbol: str) -> str:
        """
        Infer the trading currency of a stock from its exchange suffix.

        Common suffixes for Polish retail investors:
        - ``.WA`` — Warsaw Stock Exchange (PLN)
        - ``.DE``, ``.F`` — Frankfurt (EUR)
        - ``.L`` — London (GBP)
        - No suffix — US market (USD, default)
        """
        _SUFFIX_CURRENCY = {
            ".WA": "PLN",
            ".L": "GBP",
            ".DE": "EUR",
            ".F": "EUR",
            ".PA": "EUR",
            ".AS": "EUR",
            ".MI": "EUR",
            ".MC": "EUR",
            ".TO": "CAD",
            ".AX": "AUD",
            ".HK": "HKD",
            ".T": "JPY",
        }
        for suffix, currency in _SUFFIX_CURRENCY.items():
            if symbol.endswith(suffix):
                return currency
        return "USD"

    # ---- Fallback valuation ----

    def _get_value_from_last_transaction(self, user_asset: UserAsset) -> Decimal:
        """Fallback: value from last transaction price when calculator is unavailable."""
        try:
            last_tx = (
                Transactions.objects.filter(
                    owner=user_asset.owner,
                    product=user_asset.ownedAsset,
                )
                .order_by("-date", "-id")
                .first()
            )
            if last_tx and last_tx.price and last_tx.price > 0:
                return last_tx.price * user_asset.quantity
        except Exception as e:
            logger.warning(
                "Failed to value asset %s from its last transaction: %s",
                user_asset.ownedAsset_id,
                e,
            )
        return Decimal("0")

    def get_asset_market_value(
        self,
        user_asset: UserAsset,
        target_currency: str | None = None,
    ) -> Decimal:
        """
        Calculate current market value for a single UserAsset.
        Uses the same calculators as get_portfolio_composition.
        """
        currency = target_currency or self.default_currency
        asset = user_asset.ownedAsset
        asset_type = asset.asset_type

        asset_data = {
            "symbol": asset.symbol,
            "quantity": user_asset.quantity,
            "name": asset.name,
            "asset_type": asset_type,
        }

        if asset_type == "bonds":
            first_transaction = (
                Transactions.objects.filter(
                    owner=user_asset.owner,
                    product=asset,
                )
                .order_by("date", "id")
                .first()
            )
            purchase_date = first_transaction.date if first_transaction else None
            asset_data.update(
                {
                    "bond_type": asset.bond_type,
                    "face_value": asset.face_value or Decimal("100"),
                    "maturity_date": asset.maturity_date,
                    "interest_rate_type": asset.interest_rate_type,
                    "interest_rate": asset.interest_rate,
                    "wibor_margin": asset.wibor_margin,
                    "inflation_margin": asset.inflation_margin,
                    "base_interest_rate": asset.base_interest_rate,
                    "wibor_type": "3M",
                    "purchase_date": purchase_date,
                }
            )

        calculator = self._get_calculator_for_asset_type(asset_type)
        if calculator is None:
            return self._get_value_from_last_transaction(user_asset)

        current_value = calculator.get_current_value(asset_data, currency)
        if current_value is None:
            return self._get_value_from_last_transaction(user_asset)

        return current_value

    def _get_calculator_for_asset_type(self, asset_type: str) -> AssetCalculator | None:
        """
        Get the appropriate calculator for a given asset type.

        Args:
            asset_type: Type of asset (from Asset.AssetType)

        Returns:
            AssetCalculator instance or None if not available
        """
        # Map asset types to calculator keys
        type_mapping = {
            "stocks": "stocks",
            "bonds": "bonds",
            "cryptocurrencies": "cryptocurrencies",
        }

        calculator_key = type_mapping.get(asset_type)
        if calculator_key:
            return self.calculators.get(calculator_key)

        return None

    def add_calculator(self, asset_type: str, calculator: AssetCalculator) -> None:
        """
        Add or replace a calculator for a specific asset type.

        Args:
            asset_type: Type of asset
            calculator: AssetCalculator instance
        """
        self.calculators[asset_type] = calculator

    def get_calculator(self, asset_type: str) -> AssetCalculator | None:
        """
        Get the calculator for a specific asset type.

        Args:
            asset_type: Type of asset

        Returns:
            AssetCalculator instance or None if not available
        """
        return self.calculators.get(asset_type)
