from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from shardguard_parquet import card_columns


class CardNames(unittest.TestCase):
    def test_ambiguous_columns_are_not_silently_collapsed(self):
        with TemporaryDirectory() as folder:
            card = Path(folder) / "README.md"
            for duplicate in ("id", ""):
                with self.subTest(name=duplicate):
                    card.write_text(
                        "---\ndataset_info:\n  features:\n    - name: id\n"
                        f"    - name: '{duplicate}'\n---\n", encoding="utf-8"
                    )
                    with self.assertRaisesRegex(ValueError, "unique, nonempty"):
                        card_columns(card)
