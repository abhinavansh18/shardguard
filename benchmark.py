"""Warm-cache schema benchmark. Fixture creation is outside the timed region."""

import platform
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

import polars as pl

from shardguard import inspect_shards


def benchmark(root, engines):
    frame = pl.DataFrame({f"field_{i}": list(range(128)) for i in range(12)})
    for i in range(256):
        if i in (1, 128):
            frame = frame.with_columns(pl.lit(i).alias(f"late_{i}"))
        frame.write_parquet(root / f"{i:04}.parquet")
    expected = inspect_shards(root)
    timings = {name: [] for name in engines}
    for trial in range(8):
        for name in engines if trial % 2 else reversed(engines):
            start = perf_counter()
            result = engines[name](root)
            elapsed = 1000 * (perf_counter() - start)
            if result != expected:
                raise AssertionError(
                    f"{name} returned different schemas or missing paths"
                )
            if trial:
                timings[name].append(elapsed)
    print(platform.system(), platform.python_version(), "Polars", pl.__version__)
    for name, values in timings.items():
        print(
            f"{name}: median {median(values):.2f} ms, range {min(values):.2f}-{max(values):.2f} ms"
        )


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        benchmark(
            Path(directory),
            {
                "python": lambda root: inspect_shards(root, engine="python"),
                "rust": lambda root: inspect_shards(root, engine="rust"),
            },
        )
