from pathlib import Path
from tempfile import TemporaryDirectory

import polars as pl

from shardguard import inspect_shards, scan

with TemporaryDirectory() as folder:
    for i, row in enumerate([{"a": 1}, {"a": 2, "c": 3}, {"a": 4}]):
        pl.DataFrame([row]).write_parquet(Path(folder) / f"{i}.parquet")
    paths, schema, missing = inspect_shards(folder)
    try:
        print(
            "Default inference",
            pl.scan_parquet(paths, missing_columns="insert").collect().rows(),
        )
    except pl.exceptions.SchemaError as exc:
        print("Polars", str(exc).split(", hint")[0])
    print("Combined schema", schema)
    print("Absent fields", {p.name: fields for p, fields in missing.items()})
    print("ShardGuard", scan(folder).collect().rows())
