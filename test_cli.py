import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import polars as pl


class CommandTests(unittest.TestCase):
    def test_inspection_and_invalid_input(self):
        with TemporaryDirectory() as folder:

            def inspect():
                return subprocess.run(
                    [sys.executable, "-m", "shardguard_parquet", folder],
                    check=False,
                    capture_output=True,
                    text=True,
                )

            empty = inspect()
            self.assertEqual(empty.returncode, 2)
            self.assertIn("at least one", empty.stderr)
            pl.DataFrame({"a": [1]}).write_parquet(Path(folder) / "1.parquet")
            pl.DataFrame({"b": [2]}).write_parquet(Path(folder) / "2.parquet")
            result = inspect()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("1.parquet: absent ['b']", result.stdout)
            pl.DataFrame({"a": ["bad"]}).write_parquet(Path(folder) / "3.parquet")
            self.assertEqual(inspect().returncode, 2)

    def test_console_entry(self):
        from shardguard_parquet import main

        self.assertTrue(callable(main))
