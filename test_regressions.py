import unittest
from unittest.mock import patch

import regressions


class RunnerTests(unittest.TestCase):
    def test_aliases_run_once(self):
        self.assertEqual(len(regressions.select(["hf-8789", "hf-8608"])), 1)

    def test_wrong_rows_fail(self):
        with patch("regressions.scan") as reader:
            reader.return_value.collect.return_value.rows.return_value = [(1,), (2,)]
            with self.assertRaises(AssertionError):
                regressions.run_case("polars-27280")
