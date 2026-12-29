"""
Bonds entered by hand used to land in the catalog shared by all users. Give each of
them to the people who hold it. The entries do not say who added them, so:

- series from seed_polish_bonds and bonds added or edited in the admin stay shared,
- a bond held by one user becomes private to that user,
- a bond held by several users is copied, so each of them has their own,
- a bond nobody holds stays shared and is logged for review in the admin.
"""

import logging

from django.conf import settings
from django.db import migrations

logger = logging.getLogger(__name__)

# Terms from polish_treasury_bonds.json: (interest_rate, wibor_margin, inflation_margin,
# base_interest_rate, maturity_date)
SEEDED_TERMS = {
    "OS0424": (6.5, None, None, None, "2024-04-15"),
    "OS1024": (6.75, None, None, None, "2024-10-15"),
    "OTS0424": (6.0, None, None, None, "2024-04-15"),
    "DOR0425": (None, 1.5, None, None, "2025-04-15"),
    "ROR0426": (None, None, 1.0, 2.5, "2026-04-15"),
    "EDO0429": (None, None, 1.25, 2.0, "2029-04-15"),
}


def _number(value):
    return None if value is None else float(value)


def _terms(bond):
    return (
        _number(bond.interest_rate),
        _number(bond.wibor_margin),
        _number(bond.inflation_margin),
        _number(bond.base_interest_rate),
        str(bond.maturity_date),
    )


def make_manual_bonds_private(apps, schema_editor):
    Asset = apps.get_model("base", "Asset")
    Transactions = apps.get_model("portfolio", "Transactions")
    UserAsset = apps.get_model("portfolio", "UserAsset")
    LogEntry = apps.get_model("admin", "LogEntry")

    # action_flag: 1 = added, 2 = changed
    from_admin = set(
        LogEntry.objects.filter(
            content_type__app_label="base", content_type__model="asset", action_flag__in=(1, 2)
        ).values_list("object_id", flat=True)
    )

    for bond in list(Asset.objects.filter(asset_type="bonds", created_by__isnull=True)):
        if bond.symbol in SEEDED_TERMS:
            if _terms(bond) != SEEDED_TERMS[bond.symbol]:
                logger.warning(
                    "Catalog bond %s (id %s) differs from the seed file; check it in the admin",
                    bond.symbol,
                    bond.pk,
                )
            continue
        if str(bond.pk) in from_admin:
            continue

        original_id = bond.pk
        holders = sorted(
            set(Transactions.objects.filter(product_id=original_id).values_list("owner_id", flat=True))
            | set(UserAsset.objects.filter(ownedAsset_id=original_id).values_list("owner_id", flat=True))
        )
        if not holders:
            logger.warning(
                "Bond %r (id %s) is not held by anyone and stays in the shared catalog; "
                "check it in the admin",
                bond.name,
                original_id,
            )
            continue

        bond.created_by_id = holders[0]
        bond.save()
        for owner_id in holders[1:]:
            bond.pk = None
            bond._state.adding = True
            bond.created_by_id = owner_id
            bond.save()
            Transactions.objects.filter(owner_id=owner_id, product_id=original_id).update(
                product_id=bond.pk
            )
            UserAsset.objects.filter(owner_id=owner_id, ownedAsset_id=original_id).update(
                ownedAsset_id=bond.pk
            )


class Migration(migrations.Migration):

    dependencies = [
        ("portfolio", "0008_watchlistitem"),
        ("base", "0006_asset_created_by"),
        ("admin", "0003_logentry_add_action_flag_choices"),
        ("contenttypes", "0002_remove_content_type_name"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(make_manual_bonds_private, migrations.RunPython.noop),
    ]
