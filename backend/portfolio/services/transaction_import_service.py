"""
Import transactions from normalized rows produced by infrastructure parsers.

Parsers (per broker / file format) map source data into ``NormalizedTransactionImportRow``;
this module validates, resolves assets and prices, persists ``Transactions``, and updates positions.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import List, Optional, Sequence, Tuple

from django.contrib.auth.models import User
from django.db import IntegrityError
from rest_framework import serializers

from portfolio.models import Transactions
from portfolio.services.portfolio_snapshots import PortfolioSnapshotService
from portfolio.services.transaction_service import (
    get_or_create_asset,
    record_transaction,
    resolve_price_and_currency,
)

logger = logging.getLogger(__name__)


@dataclass
class NormalizedTransactionImportRow:
    """
    Broker-agnostic row after parsing. Infrastructure adapters fill this structure.
    """

    transaction_type: str
    quantity: float
    price: Optional[float]
    trade_date: date
    source_row_index: Optional[int] = None
    currency: Optional[str] = None
    external_id: Optional[str] = None
    product_id: Optional[int] = None
    symbol: Optional[str] = None
    name: Optional[str] = None
    asset_type: Optional[str] = None
    bond_type: Optional[str] = None
    bond_series: Optional[str] = None
    maturity_date: Optional[date] = None
    interest_rate_type: Optional[str] = None
    interest_rate: Optional[Decimal] = None
    wibor_margin: Optional[Decimal] = None
    inflation_margin: Optional[Decimal] = None
    base_interest_rate: Optional[Decimal] = None
    face_value: Optional[Decimal] = None


@dataclass
class TransactionImportRowOutcome:
    source_row_index: Optional[int]
    status: str  # "created" | "skipped_duplicate" | "error"
    transaction_id: Optional[int] = None
    message: Optional[str] = None


@dataclass
class TransactionImportResult:
    outcomes: List[TransactionImportRowOutcome] = field(default_factory=list)

    @property
    def created_count(self) -> int:
        return sum(1 for o in self.outcomes if o.status == "created")


def _normalize_external_id(raw: Optional[str]) -> Optional[str]:
    if raw is None:
        return None
    s = str(raw).strip()
    return s or None


def _coerce_transaction_type(value: str) -> str:
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValueError("transaction_type is required")
    v = str(value).strip().upper()
    if v in ("B", "BUY"):
        return Transactions.transaction_type.BUY
    if v in ("S", "SELL"):
        return Transactions.transaction_type.SELL
    raise ValueError(f"Unknown transaction_type: {value!r}")


class _RowRejected(Exception):
    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _validate_row(user: User, row: NormalizedTransactionImportRow) -> str:
    """Check a row before touching assets or prices; return its transaction type."""
    try:
        tx_type = _coerce_transaction_type(row.transaction_type)
    except ValueError as e:
        raise _RowRejected("error", str(e))

    if row.quantity is None or row.quantity <= 0:
        raise _RowRejected("error", "quantity must be positive")

    external_id = _normalize_external_id(row.external_id)
    if external_id and Transactions.objects.filter(
        owner=user, external_id=external_id
    ).exists():
        raise _RowRejected("skipped_duplicate", "external_id already imported")

    if not (row.product_id or row.symbol or row.name):
        raise _RowRejected("error", "product_id, symbol, or name is required")
    return tx_type


def _asset_for_row(row: NormalizedTransactionImportRow):
    return get_or_create_asset(
        symbol=row.symbol,
        name=row.name,
        asset_type=row.asset_type,
        product_id=row.product_id,
        bond_type=row.bond_type,
        bond_series=row.bond_series,
        maturity_date=row.maturity_date,
        interest_rate_type=row.interest_rate_type,
        interest_rate=row.interest_rate,
        wibor_margin=row.wibor_margin,
        inflation_margin=row.inflation_margin,
        base_interest_rate=row.base_interest_rate,
        face_value=row.face_value,
    )


def _save_row(
    user: User,
    row: NormalizedTransactionImportRow,
    *,
    stock_fetcher=None,
    crypto_fetcher=None,
) -> Transactions:
    tx_type = _validate_row(user, row)
    asset = _asset_for_row(row)
    price, market_currency = resolve_price_and_currency(
        user,
        asset,
        symbol=row.symbol or asset.symbol,
        asset_type=row.asset_type or asset.asset_type,
        trade_date=row.trade_date,
        price_value=row.price,
        stock_fetcher=stock_fetcher,
        crypto_fetcher=crypto_fetcher,
    )
    try:
        return record_transaction(
            owner=user,
            product=asset,
            transactionType=tx_type,
            quantity=Decimal(str(row.quantity)),
            price=price if price is not None else Decimal('0'),
            date=row.trade_date,
            currency=row.currency or market_currency,
            external_id=_normalize_external_id(row.external_id),
        )
    except IntegrityError:
        raise _RowRejected("skipped_duplicate", "external_id conflict")


def _process_single_import_row(
    user: User,
    row: NormalizedTransactionImportRow,
    *,
    stock_fetcher=None,
    crypto_fetcher=None,
) -> TransactionImportRowOutcome:
    idx = row.source_row_index
    try:
        tx = _save_row(
            user, row, stock_fetcher=stock_fetcher, crypto_fetcher=crypto_fetcher
        )
    except _RowRejected as e:
        return TransactionImportRowOutcome(
            source_row_index=idx, status=e.status, message=e.message
        )
    except serializers.ValidationError as e:
        return TransactionImportRowOutcome(
            source_row_index=idx, status="error", message=str(e.detail)
        )
    return TransactionImportRowOutcome(
        source_row_index=idx, status="created", transaction_id=tx.id
    )


def _processing_order(row: NormalizedTransactionImportRow) -> Tuple[date, bool]:
    """Oldest first, and buys before sells on the same day."""
    is_sell = str(row.transaction_type).strip().upper() in ("S", "SELL")
    return row.trade_date, is_sell


def _rebuild_snapshots_after_import(
    user: User,
    result: TransactionImportResult,
    rows: Sequence[NormalizedTransactionImportRow],
    *,
    rebuild_snapshots: bool,
) -> None:
    if not rebuild_snapshots or result.created_count == 0:
        return
    min_trade_date: Optional[date] = None
    for row, outcome in zip(rows, result.outcomes):
        if outcome.status != "created":
            continue
        if min_trade_date is None or row.trade_date < min_trade_date:
            min_trade_date = row.trade_date
    if min_trade_date is None:
        return
    try:
        service = PortfolioSnapshotService()
        service.build_snapshots_for_user(
            user=user,
            start_date=min_trade_date,
            end_date=date.today(),
        )
    except Exception:
        logger.exception("Snapshot rebuild failed after transaction import")


def import_normalized_transactions(
    user: User,
    rows: Sequence[NormalizedTransactionImportRow],
    *,
    rebuild_snapshots: bool = True,
    stock_fetcher=None,
    crypto_fetcher=None,
) -> TransactionImportResult:
    """
    Persist normalized import rows for ``user``.

    Rows are processed by trade date, so a file listing the newest trades first
    does not have its sells rejected. Outcomes keep the order of ``rows``.

    Rows with ``external_id`` already present for this user are skipped (idempotent re-import).
    """
    outcomes: List[Optional[TransactionImportRowOutcome]] = [None] * len(rows)
    for i in sorted(range(len(rows)), key=lambda i: _processing_order(rows[i])):
        outcomes[i] = _process_single_import_row(
            user,
            rows[i],
            stock_fetcher=stock_fetcher,
            crypto_fetcher=crypto_fetcher,
        )
    result = TransactionImportResult(outcomes=outcomes)
    _rebuild_snapshots_after_import(
        user, result, rows, rebuild_snapshots=rebuild_snapshots
    )
    return result
