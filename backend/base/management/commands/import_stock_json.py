import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from base.models import Asset
from base.serializers import AssetSerializer


class Command(BaseCommand):
    help = "Import a stock catalog from majorStocks.json or xtbSymbols.json."

    def add_arguments(self, parser):
        parser.add_argument("path", type=Path)

    def handle(self, *args, **options):
        try:
            rows = json.loads(options["path"].read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise CommandError(f"Cannot read stock catalog: {exc}") from exc
        if not isinstance(rows, list):
            raise CommandError("Expected a JSON array of stocks.")

        added = skipped = errors = 0
        for index, row in enumerate(rows, start=1):
            symbol = row.get("symbol") if isinstance(row, dict) else None
            if not isinstance(symbol, str) or not symbol.strip():
                self.stderr.write(f"Row {index}: missing or invalid stock symbol")
                errors += 1
                continue
            symbol = symbol.strip()
            if Asset.objects.catalog().filter(symbol=symbol).exists():
                skipped += 1
                continue
            serializer = AssetSerializer(
                data={
                    "symbol": symbol,
                    "name": row.get("name") or row.get("description"),
                    "asset_type": Asset.AssetType.STOCKS,
                }
            )
            if not serializer.is_valid():
                self.stderr.write(f"Row {index}: {serializer.errors}")
                errors += 1
                continue
            serializer.save()
            added += 1

        summary = f"Added: {added}, skipped: {skipped}, errors: {errors}"
        if errors:
            raise CommandError(summary)
        self.stdout.write(self.style.SUCCESS(summary))
