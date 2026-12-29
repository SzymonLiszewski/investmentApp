from decimal import Decimal

from rest_framework import serializers

from base.models import Asset

from .models import Transactions, WatchlistItem


class _VisibleAssetField(serializers.PrimaryKeyRelatedField):
    """Asset id; another user's private asset is reported as nonexistent."""

    def get_queryset(self):
        request = self.context.get("request")
        return Asset.objects.visible_to(request.user if request else None)


class TransactionSerializer(serializers.ModelSerializer):
    product = _VisibleAssetField(required=False)
    price = serializers.DecimalField(
        max_digits=18, decimal_places=4, required=False, allow_null=True
    )
    quantity = serializers.DecimalField(max_digits=18, decimal_places=8)

    # Optional fields for creating asset if it doesn't exist
    symbol = serializers.CharField(
        required=False, allow_null=True, allow_blank=True, write_only=True
    )
    name = serializers.CharField(required=False, allow_null=True, allow_blank=True, write_only=True)
    asset_type = serializers.CharField(required=False, write_only=True)

    # Bond-specific fields (for manual entry)
    bond_type = serializers.CharField(
        required=False, allow_null=True, allow_blank=True, write_only=True
    )
    bond_series = serializers.CharField(
        required=False, allow_null=True, allow_blank=True, write_only=True
    )
    maturity_date = serializers.DateField(required=False, allow_null=True, write_only=True)
    interest_rate_type = serializers.CharField(
        required=False, allow_null=True, allow_blank=True, write_only=True
    )
    interest_rate = serializers.DecimalField(
        max_digits=5, decimal_places=2, required=False, allow_null=True, write_only=True
    )
    wibor_margin = serializers.DecimalField(
        max_digits=5, decimal_places=2, required=False, allow_null=True, write_only=True
    )
    inflation_margin = serializers.DecimalField(
        max_digits=5, decimal_places=2, required=False, allow_null=True, write_only=True
    )
    base_interest_rate = serializers.DecimalField(
        max_digits=5, decimal_places=2, required=False, allow_null=True, write_only=True
    )
    face_value = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False, allow_null=True, write_only=True
    )

    class Meta:
        model = Transactions
        fields = [
            "owner",
            "product",
            "transactionType",
            "quantity",
            "price",
            "date",
            "currency",
            "external_id",
            "symbol",
            "name",
            "asset_type",
            "bond_type",
            "bond_series",
            "maturity_date",
            "interest_rate_type",
            "interest_rate",
            "wibor_margin",
            "inflation_margin",
            "base_interest_rate",
            "face_value",
        ]
        extra_kwargs = {
            "owner": {"read_only": True},
            "currency": {"required": False, "allow_null": True},
            "external_id": {"required": False},
        }

    def validate(self, data):
        asset_type = data.get("asset_type")
        if asset_type == "bonds":
            interest_rate_type = data.get("interest_rate_type")
            if interest_rate_type == "fixed" and not data.get("interest_rate"):
                raise serializers.ValidationError(
                    {"interest_rate": "Interest rate is required for fixed rate bonds"}
                )
            elif interest_rate_type == "variable_wibor" and data.get("wibor_margin") is None:
                raise serializers.ValidationError(
                    {"wibor_margin": "WIBOR margin is required for variable rate bonds"}
                )
            elif interest_rate_type == "indexed_inflation" and data.get("inflation_margin") is None:
                raise serializers.ValidationError(
                    {"inflation_margin": "Inflation margin is required for inflation-indexed bonds"}
                )
        return data

    def create(self, validated_data):
        # Remove write_only fields that don't belong to Transactions model
        for field in [
            "symbol",
            "name",
            "asset_type",
            "bond_type",
            "bond_series",
            "maturity_date",
            "interest_rate_type",
            "interest_rate",
            "wibor_margin",
            "inflation_margin",
            "base_interest_rate",
            "face_value",
        ]:
            validated_data.pop(field, None)
        return Transactions.objects.create(**validated_data)


_DATE_ERROR = "Invalid {} format. Use YYYY-MM-DD"


def _date_field(name):
    return serializers.DateField(
        required=False,
        input_formats=["%Y-%m-%d"],
        error_messages={"invalid": _DATE_ERROR.format(name)},
    )


def _number_field(**kwargs):
    return serializers.DecimalField(max_digits=None, decimal_places=None, required=False, **kwargs)


class BondCalculationSerializer(serializers.Serializer):
    """Input of the bond calculator: an existing bond, or its parameters."""

    quantity = serializers.DecimalField(
        max_digits=None,
        decimal_places=None,
        error_messages={"required": "Quantity is required"},
    )
    purchase_date = _date_field("purchase_date")
    projected_inflation = _number_field()
    asset_id = serializers.IntegerField(required=False)
    maturity_date = _date_field("maturity_date")
    face_value = _number_field(default=Decimal("100"))
    interest_rate_type = serializers.CharField(default="fixed", allow_blank=True, allow_null=True)
    interest_rate = _number_field(default=None)
    wibor_margin = _number_field(default=None)
    inflation_margin = _number_field(default=None)
    base_interest_rate = _number_field(default=None)
    wibor_type = serializers.CharField(default="3M", allow_blank=True, allow_null=True)

    # For these, an empty value or 0 means "not given"
    _OPTIONAL_WHEN_EMPTY = (
        "quantity",
        "purchase_date",
        "projected_inflation",
        "asset_id",
        "maturity_date",
        "interest_rate",
        "wibor_margin",
        "inflation_margin",
        "base_interest_rate",
    )

    def to_internal_value(self, data):
        given = {
            key: value
            for key, value in data.items()
            if value or key not in self._OPTIONAL_WHEN_EMPTY
        }
        return super().to_internal_value(given)

    def validate(self, data):
        if not data.get("asset_id") and not data.get("maturity_date"):
            raise serializers.ValidationError(
                "maturity_date is required when asset_id is not provided"
            )
        return data


class ValueHistoryRefreshSerializer(serializers.Serializer):
    # Same list as in the frontend's CurrencySelector
    currency = serializers.ChoiceField(choices=["PLN", "USD", "EUR", "GBP", "CHF", "JPY", "CAD"])


class WatchlistItemSerializer(serializers.ModelSerializer):
    asset_id = serializers.PrimaryKeyRelatedField(
        source="asset",
        queryset=Asset.objects.filter(asset_type=Asset.AssetType.STOCKS),
    )
    symbol = serializers.CharField(source="asset.symbol", read_only=True)
    name = serializers.CharField(source="asset.name", read_only=True)

    class Meta:
        model = WatchlistItem
        fields = ["asset_id", "symbol", "name"]
