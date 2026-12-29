import re

from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from rest_framework.validators import UniqueValidator

from .models import Asset, EconomicData

MIN_PASSWORD_LENGTH = 8


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "password"]
        extra_kwargs = {"password": {"write_only": True}}

    def validate_password(self, value):
        if len(value) < MIN_PASSWORD_LENGTH:
            raise serializers.ValidationError(
                f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
            )
        validate_password(value)
        if not re.search(r"[A-Z]", value):
            raise serializers.ValidationError(
                "Password must contain at least one uppercase letter."
            )
        if not re.search(r"[a-z]", value):
            raise serializers.ValidationError(
                "Password must contain at least one lowercase letter."
            )
        if not re.search(r"\d", value):
            raise serializers.ValidationError("Password must contain at least one digit.")
        return value

    def create(self, validated_data):
        user = User.objects.create_user(**validated_data)
        return user


class AssetSerializer(serializers.ModelSerializer):
    class Meta:
        model = Asset
        fields = [
            "id",
            "symbol",
            "name",
            "asset_type",
            "bond_type",
            "bond_series",
            "maturity_date",
            "interest_rate",
            "face_value",
            "interest_rate_type",
            "wibor_margin",
            "inflation_margin",
            "base_interest_rate",
        ]
        extra_kwargs = {
            "symbol": {
                "required": False,
                "allow_null": True,
                "allow_blank": True,
                "validators": [UniqueValidator(queryset=Asset.objects.catalog())],
            },
            "name": {"required": True},
            "bond_type": {"required": False, "allow_null": True, "allow_blank": True},
            "bond_series": {"required": False, "allow_null": True, "allow_blank": True},
            "maturity_date": {"required": False, "allow_null": True},
            "interest_rate": {"required": False, "allow_null": True},
            "face_value": {"required": False, "allow_null": True},
            "interest_rate_type": {"required": False, "allow_null": True, "allow_blank": True},
            "wibor_margin": {"required": False, "allow_null": True},
            "inflation_margin": {"required": False, "allow_null": True},
            "base_interest_rate": {"required": False, "allow_null": True},
        }

    def validate(self, data):
        asset_type = data.get("asset_type", Asset.AssetType.STOCKS)

        if asset_type == Asset.AssetType.STOCKS and not data.get("symbol"):
            raise serializers.ValidationError({"symbol": "Symbol is required for stocks"})

        return data


class PrivateAssetSerializer(AssetSerializer):
    """An asset of one user; its symbol may repeat one from the shared catalog."""

    class Meta(AssetSerializer.Meta):
        extra_kwargs = {
            **AssetSerializer.Meta.extra_kwargs,
            "symbol": {
                "required": False,
                "allow_null": True,
                "allow_blank": True,
                "validators": [],
            },
        }


class _NonZeroFloatField(serializers.FloatField):
    """Float output; a stored 0 is reported as null."""

    def to_representation(self, value):
        return float(value) if value else None


class BondSeriesSerializer(serializers.ModelSerializer):
    interest_rate = _NonZeroFloatField()
    wibor_margin = _NonZeroFloatField()
    inflation_margin = _NonZeroFloatField()
    base_interest_rate = _NonZeroFloatField()
    face_value = serializers.SerializerMethodField()

    class Meta:
        model = Asset
        fields = [
            "id",
            "symbol",
            "name",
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

    def get_face_value(self, bond):
        return float(bond.face_value) if bond.face_value else 100.0


class EconomicDataSerializer(serializers.ModelSerializer):
    wibor_3m = serializers.FloatField()
    wibor_6m = serializers.FloatField()
    inflation_cpi = serializers.FloatField()

    class Meta:
        model = EconomicData
        fields = ["date", "wibor_3m", "wibor_6m", "inflation_cpi"]
