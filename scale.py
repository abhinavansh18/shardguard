"""Windows scaling benchmark. Run with system Python and psutil."""

import json
import subprocess
import sys
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter, sleep


def worker(root, mode, count):
    import polars as pl

    from shardguard import inspect_shards

    base = {f"f{i}": pl.Int64 for i in range(12)}
    if mode == "generate":
        frame = pl.DataFrame({key: list(range(128)) for key in base})
        for i in range(count):
            if i == count // 2:
                frame = frame.with_columns(pl.lit(1, dtype=pl.Int64).alias("late"))
            with (root / f"{i:05}.parquet").open("xb") as output:
                frame.write_parquet(output)
        return
    start = perf_counter()
    paths, schema, missing = inspect_shards(root, engine=mode)
    elapsed = perf_counter() - start
    if schema != {**base, "late": pl.Int64} or len(paths) != count:
        raise AssertionError("schema or file count mismatch")
    for i, path in enumerate(paths):
        if path.name != f"{i:05}.parquet" or missing[path] != (
            ["late"] if i < count // 2 else []
        ):
            raise AssertionError(path)
    print(elapsed)


def measure(root, mode, count):
    import psutil

    command = [
        str(Path(__file__).parent / ".venv/Scripts/python.exe"),
        __file__,
        str(root),
        mode,
        str(count),
    ]
    if mode == "generate":
        subprocess.run(command, check=True)
        return
    peak = 0
    with subprocess.Popen(command, stdout=subprocess.PIPE) as proc:
        parent = psutil.Process(proc.pid)
        while proc.poll() is None:
            try:
                processes = [parent, *parent.children(recursive=True)]
                peak = max(peak, sum(p.memory_info().rss for p in processes))
            except psutil.NoSuchProcess:
                pass
            sleep(0.025)
        if proc.returncode:
            raise RuntimeError(f"{mode} worker failed")
        return [round(float(proc.stdout.read()), 4), round(peak / 2**20, 1)]


def run(count):
    with TemporaryDirectory() as directory:
        measure(directory, "generate", count)
        samples = {"python": [], "rust": []}
        for trial in range(4):
            for mode in samples if trial % 2 else reversed(samples):
                result = measure(directory, mode, count)
                print(count, trial, mode, result, flush=True)
                if trial:
                    samples[mode].append(result)
        for mode, values in samples.items():
            print(
                mode,
                "median seconds",
                median(v[0] for v in values),
                "max MiB",
                max(v[1] for v in values),
            )
        print(json.dumps(samples), flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 4:
        worker(Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]))
    else:
        for size in (1000, 10000):
            run(size)
