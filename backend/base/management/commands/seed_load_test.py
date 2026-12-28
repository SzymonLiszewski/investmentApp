"""
Accounts for the JMeter load test (tests/performance): loadtest_1 .. loadtest_N,
each with the same transactions, positions and snapshots as the demo user.
"""

import re

from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from portfolio.models import PortfolioSnapshot, Transactions, UserAsset

USERNAME_PREFIX = "loadtest_"

# (model, field pointing at the user)
PORTFOLIO_MODELS = (
    (Transactions, "owner"),
    (UserAsset, "owner"),
    (PortfolioSnapshot, "user"),
)


def load_test_users():
    return User.objects.filter(username__regex=rf"^{re.escape(USERNAME_PREFIX)}\d+$")


class Command(BaseCommand):
    help = "Create (or with --delete remove) the loadtest_* accounts used by the load test."

    def add_arguments(self, parser):
        parser.add_argument("--users", type=int, default=200)
        parser.add_argument("--password", default="LoadTest123!")
        parser.add_argument(
            "--delete",
            action="store_true",
            help="Remove the loadtest_* accounts and all their data, then exit.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        # Always start clean, so repeated runs measure portfolios of the same size.
        removed = load_test_users().count()
        load_test_users().delete()
        if removed:
            self.stdout.write(f"Removed {removed} load test account(s).")
        if options["delete"]:
            return
        if options["users"] < 1:
            raise CommandError("--users must be at least 1")

        password = make_password(options["password"])  # hashing is slow, so do it once
        users = User.objects.bulk_create(
            [
                User(username=f"{USERNAME_PREFIX}{number}", password=password)
                for number in range(1, options["users"] + 1)
            ]
        )

        template, *others = users
        call_command("seed_demo_transactions", username=template.username, stdout=self.stdout)
        for model, user_field in PORTFOLIO_MODELS:
            self._copy_rows(model, user_field, template, others)
        self.stdout.write(self.style.SUCCESS(f"Created {len(users)} load test account(s)."))

    def _copy_rows(self, model, user_field, template, users):
        rows = list(model.objects.filter(**{user_field: template}))
        copies = []
        for user in users:
            for row in rows:
                values = {
                    field.attname: getattr(row, field.attname)
                    for field in model._meta.concrete_fields
                    if not field.primary_key
                }
                values[f"{user_field}_id"] = user.id
                copies.append(model(**values))
        model.objects.bulk_create(copies, batch_size=1000)
