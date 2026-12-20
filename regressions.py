"""Offline regression cases. Each run creates its own temporary Parquet files."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import polars as pl

from shardguard import inspect_shards, scan


def check_rows(root, rows, expected):
    for index, row in enumerate(rows):
        pl.DataFrame([row]).write_parquet(root / f"{index}.parquet")
    actual = scan(root).collect().rows()
    if actual != expected:
        raise AssertionError(f"expected {expected!r}, got {actual!r}")


def late_column(root):
    check_rows(root, [{"a": 1}, {"a": 2, "c": 3}], [(1, None), (2, 3)])


def middle_column(root):
    check_rows(
        root, [{"a": 1}, {"a": 2, "c": 3}, {"a": 4}], [(1, None), (2, 3), (4, None)]
    )


def stale_card(root):
    card = root / "README.md"
    shard = root / "train.parquet"
    header = (
        "---\ndataset_info:\n  features:\n  - name: old_column\n    dtype: int64\n---\n"
    )
    card.write_text(header, encoding="utf-8")
    frame = pl.DataFrame({"old_column": [1, 2]})
    frame.write_parquet(shard)
    inspect_shards(root, card=card)
    frame.rename({"old_column": "new_column"}).write_parquet(shard)
    try:
        inspect_shards(root, card=card)
    except ValueError as exc:
        if not all(
            name in str(exc) for name in ("train.parquet", "old_column", "new_column")
        ):
            raise
    else:
        raise AssertionError("stale card accepted")
    card.write_text(header.replace("old_column", "new_column"), encoding="utf-8")
    inspect_shards(root, card=card)


def nested_fields(root):
    check_rows(
        root,
        [{"other_data": {"x": 1}}, {"other_data": {"y": 2}}],
        [({"x": 1, "y": None},), ({"x": None, "y": 2},)],
    )
    paths, _, missing = inspect_shards(root)
    if [missing[p] for p in paths] != [["other_data.y"], ["other_data.x"]]:
        raise AssertionError(f"unexpected missing fields: {missing}")


CASES = {
    "duckdb-13976": nested_fields,
    "polars-27280": late_column,
    "middle-column": middle_column,
    "hf-8789": stale_card,
}
ALIASES = {"hf-8608": "hf-8789"}


def select(names):
    return list(dict.fromkeys(ALIASES.get(name, name) for name in names)) or list(CASES)


def run_case(name):
    with TemporaryDirectory() as folder:
        CASES[ALIASES.get(name, name)](Path(folder))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", nargs="*", help=", ".join([*CASES, *ALIASES]))
    names = select(parser.parse_args().cases)
    for name in names:
        if name not in CASES:
            parser.error(f"unknown case {name!r}")
    print(f"Polars {pl.__version__}")
    failed = 0
    for name in names:
        try:
            run_case(name)
        except (AssertionError, ValueError, OSError, pl.exceptions.PolarsError) as exc:
            print(f"FAIL {name}: {exc}")
            failed += 1
        else:
            print(f"PASS {name}")
    print(f"{len(names) - failed}/{len(names)} passed")
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
