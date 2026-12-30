import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from base.models import Asset


class StockJsonImportTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "stocks.json"

    def test_both_formats_and_repeated_import(self):
        rows = [{"symbol": "ABC", "name": "First"}, {"symbol": "XYZ", "description": "Second"}]
        self.path.write_text(json.dumps(rows))
        for _ in range(2):
            call_command("import_stock_json", str(self.path), stdout=StringIO())
        self.assertCountEqual(
            Asset.objects.catalog().values_list("symbol", "name"),
            [("ABC", "First"), ("XYZ", "Second")],
        )

    def test_reports_bad_rows_and_keeps_valid_ones(self):
        self.path.write_text('[{}, {"symbol":"ABC","name":"First"}]')
        with self.assertRaisesMessage(CommandError, "Added: 1, skipped: 0, errors: 1"):
            call_command("import_stock_json", str(self.path), stderr=StringIO())
        self.assertTrue(Asset.objects.catalog().filter(symbol="ABC").exists())
