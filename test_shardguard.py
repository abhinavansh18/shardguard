import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pyarrow as pa
import pyarrow.parquet as pq

from shardguard import inspect_shards, scan


class ShardTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write(self, index, **columns):
        pq.write_table(pa.table(columns), self.root / f"{index}.parquet")

    @patch.dict("os.environ", {"SHARDGUARD_ENGINE": "invalid"})
    def test_explicit_engine_overrides_environment(self):
        self.write(1, a=[1])
        with self.assertRaisesRegex(ValueError, "Unknown engine: invalid"):
            inspect_shards(self.root)
        paths, _, _ = inspect_shards(self.root, engine="python")
        self.assertEqual(paths, [self.root / "1.parquet"])

    def test_directory_with_parquet_suffix(self):
        (self.root / "archive.parquet").mkdir()
        self.write(1, a=[1])
        paths, _, _ = inspect_shards(self.root)
        self.assertEqual(paths, [self.root / "1.parquet"])

    def test_missing_folder(self):
        with self.assertRaisesRegex(FileNotFoundError, "missing"):
            inspect_shards(self.root / "missing")
        self.write(1, a=[1])
        with self.assertRaisesRegex(NotADirectoryError, "1.parquet"):
            inspect_shards(self.root / "1.parquet")

    def test_middle_only_column(self):
        self.write(1, a=[1])
        self.write(2, a=[2], c=[3])
        self.write(3, a=[4])
        paths, _, missing = inspect_shards(self.root)
        self.assertEqual(missing[paths[0]], ["c"])
        self.assertEqual(missing[paths[-1]], ["c"])
        self.assertEqual(
            scan(self.root).collect().rows(), [(1, None), (2, 3), (4, None)]
        )

    def test_type_change(self):
        self.write(1, a=[1])
        self.write(2, a=["one"])
        with self.assertRaisesRegex(ValueError, "2.parquet: a"):
            scan(self.root)

    def test_empty(self):
        with self.assertRaises(ValueError):
            scan(self.root)

    def test_unchanged(self):
        self.write(1, a=[1])
        self.write(2, a=[2])
        self.assertEqual(scan(self.root).collect()["a"].to_list(), [1, 2])

    def test_stale_card_after_single_split_overwrite(self):
        self.write(1, new_column=[1])
        card = self.root / "README.md"
        card.write_text(
            "---\ndataset_info:\n  features:\n  - name: old_column\n    dtype: int64\n---\n"
        )
        with self.assertRaisesRegex(ValueError, "old_column.*new_column"):
            inspect_shards(self.root, card=card)
        card.write_text(card.read_text().replace("old_column", "new_column"))
        inspect_shards(self.root, card=card)

    def test_card_delimiter_trailing_spaces(self):
        self.write(1, a=[1])
        card = self.root / "README.md"
        header = "---  \ndataset_info:\n  features: [{name: a}]\n"
        card.write_text(header + "---  \n# Dataset\nNot YAML: [\n")
        inspect_shards(self.root, card=card)
        card.write_text(header + "  ---  \n")
        with self.assertRaisesRegex(ValueError, "complete YAML header"):
            inspect_shards(self.root, card=card)

    def test_card_checks_each_shard(self):
        self.write(1, a=[1])
        self.write(2, a=[2], b=[3])
        card = self.root / "README.md"
        card.write_text("---\ndataset_info:\n- features: [{name: a}, {name: b}]\n---\n")
        with self.assertRaisesRegex(ValueError, "1.parquet.*b"):
            inspect_shards(self.root, card=card)

    def test_invalid_card(self):
        self.write(1, a=[1])
        card = self.root / "README.md"
        for header in ["dataset_info: [", "dataset_info: [{}, {}]", "tags: []"]:
            with self.subTest(header=header), self.assertRaises(ValueError):
                card.write_text(f"---\n{header}\n---\n")
                inspect_shards(self.root, card=card)

    def test_nested_union(self):
        self.write(1, obj=[{"child": {"x": 1}}, None])
        self.write(2, obj=[{"child": {"y": 2}}])
        self.assertEqual(
            scan(self.root).collect()["obj"].to_list(),
            [{"child": {"x": 1, "y": None}}, None, {"child": {"x": None, "y": 2}}],
        )

    def test_nested_conflict(self):
        self.write(1, obj=[{"child": {"x": 1}}])
        self.write(2, obj=[{"child": {"x": "one"}}])
        with self.assertRaisesRegex(ValueError, r"2.parquet: obj\.child\.x"):
            scan(self.root)

    def test_reordered_struct_fields(self):
        self.write(1, obj=[{"x": 1, "y": 2}])
        pq.write_table(
            pa.table(
                {
                    "obj": pa.array(
                        [{"y": 3, "x": 4}],
                        type=pa.struct([("y", pa.int64()), ("x", pa.int64())]),
                    )
                }
            ),
            self.root / "2.parquet",
        )
        self.assertEqual(
            scan(self.root).collect()["obj"].to_list(),
            [{"x": 1, "y": 2}, {"x": 4, "y": 3}],
        )

    @unittest.skipUnless(Path("target/footers.exe").exists(), "build Rust helper first")
    def test_rust_footer_parity(self):
        self.write(1, obj=[{"x": 3}])
        self.write(2, obj=[{"y": 8}], extra=[True])
        self.assertEqual(
            inspect_shards(self.root, engine="rust"),
            inspect_shards(self.root, engine="python"),
        )

    @unittest.skipUnless(Path("target/footers.exe").exists(), "build Rust helper first")
    def test_rust_bad_length(self):
        (self.root / "bad.parquet").write_bytes(b"PAR1" + b"\xff" * 4 + b"PAR1")
        with self.assertRaisesRegex(ValueError, "bad.parquet"):
            inspect_shards(self.root, engine="rust")

    def test_repeated_schemas_preserve_per_file_missing_lists(self):
        for i in range(9):
            if i in (3, 4):
                self.write(i, a=[i], extra=[1])
            else:
                self.write(i, a=[i])
        paths, _, missing = inspect_shards(self.root)
        self.assertEqual(
            [missing[p] for p in paths], [["extra"]] * 3 + [[], []] + [["extra"]] * 4
        )
        missing[paths[0]].clear()
        self.assertEqual(missing[paths[1]], ["extra"])

    @unittest.skipUnless(Path("target/footers.exe").exists(), "build Rust helper first")
    def test_worker_order_and_late_error(self):
        for i in range(9):
            self.write(i, **{f"x{i}": [i]})
        self.assertEqual(
            inspect_shards(self.root, engine="rust"),
            inspect_shards(self.root, engine="python"),
        )
        (self.root / "5.parquet").write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError, "5.parquet"):
            inspect_shards(self.root, engine="rust")
