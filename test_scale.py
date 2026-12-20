import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scale import worker


class ScaleTests(unittest.TestCase):
    def test_missing_field_error(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            worker(root, "generate", 4)
            from shardguard import inspect_shards

            paths, schema, missing = inspect_shards(root)
            missing[paths[0]] = []
            with (
                patch(
                    "shardguard.inspect_shards", return_value=(paths, schema, missing)
                ),
                self.assertRaisesRegex(AssertionError, "00000"),
            ):
                worker(root, "python", 4)

    def test_generation_preserves_existing_data(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "00000.parquet"
            target.write_bytes(b"existing")
            with self.assertRaises(FileExistsError):
                worker(root, "generate", 2)
            self.assertEqual(target.read_bytes(), b"existing")
