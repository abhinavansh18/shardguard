import argparse
import os
from contextlib import closing, nullcontext
from pathlib import Path

import polars as pl


def card_columns(card):
    try:
        import yaml
    except ImportError as exc:
        raise ValueError("--card requires PyYAML. See README.md for setup.") from exc

    with Path(card).open(encoding="utf-8-sig") as stream:
        text = stream.read(1_048_577)
        header = text[:1_048_576].splitlines()
        if len(text) > 1_048_576:
            header = header[:-1]
    end = next(
        (i for i, line in enumerate(header) if i and line.rstrip(" \t") == "---"),
        None,
    )
    if not header or header[0].strip() != "---" or end is None:
        raise ValueError(
            "Expected a complete YAML header within the first million characters of the card"
        )
    try:
        metadata = yaml.safe_load("\n".join(header[1:end]))
    except (yaml.YAMLError, RecursionError) as exc:
        raise ValueError("Invalid YAML in dataset card") from exc
    info = metadata.get("dataset_info") if isinstance(metadata, dict) else None
    if isinstance(info, list) and len(info) == 1:
        info = info[0]
    features = info.get("features") if isinstance(info, dict) else None
    if not features or not isinstance(features, list):
        raise ValueError("Expected one dataset_info configuration with a features list")
    names = set()
    for feature in features:
        name = feature.get("name") if isinstance(feature, dict) else None
        if not isinstance(name, str) or not name or name in names:
            raise ValueError("Expected unique, nonempty feature names")
        names.add(name)
    return names


def merge_fields(schema, fields, path, prefix=""):
    for name, dtype in fields.items():
        if name not in schema:
            schema[name] = dtype
        elif schema[name] != dtype:
            current = schema[name]
            if isinstance(current, pl.Struct) and isinstance(dtype, pl.Struct):
                children = current.to_schema()
                merge_fields(children, dtype.to_schema(), path, f"{prefix}{name}.")
                schema[name] = pl.Struct(children)
            else:
                raise ValueError(
                    f"{path.name}: {prefix}{name} has type {dtype}, expected {current}"
                )


def absent_fields(schema, fields, prefix=""):
    for name, dtype in schema.items():
        if name not in fields:
            yield prefix + name
        elif isinstance(dtype, pl.Struct) and dtype != fields[name]:
            yield from absent_fields(
                dtype.to_schema(), fields[name].to_schema(), f"{prefix}{name}."
            )


def inspect_shards(folder, *, card=None, engine=None):
    root = Path(folder)
    if not root.exists():
        raise FileNotFoundError(f"Parquet folder not found: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"Expected a Parquet folder: {root}")
    paths = sorted(path for path in root.glob("*.parquet") if not path.is_dir())
    if not paths:
        raise ValueError("Expected at least one .parquet file")
    schema = {}
    runs = []
    expected = card_columns(card) if card is not None else None
    engine = engine or os.getenv("SHARDGUARD_ENGINE", "python")
    if engine == "rust":
        from _shardguard_rust import footer_sources

        context = closing(footer_sources(paths))
    elif engine == "python":
        context = nullcontext(paths)
    else:
        raise ValueError(f"Unknown engine: {engine}")
    with context as sources:
        for index, (path, source) in enumerate(zip(paths, sources, strict=True)):
            fields = pl.read_parquet_schema(source)
            # Adjacent shards usually share a schema. Keep one per run.
            if runs and fields == runs[-1][1]:
                continue
            runs.append((index, fields))
            if expected is not None and expected != set(fields):
                raise ValueError(
                    f"{path.name}: card-only columns {sorted(expected - fields.keys())!r}, "
                    f"file-only columns {sorted(fields.keys() - expected)!r}"
                )
            merge_fields(schema, fields, path)
    missing = {}
    for i, (start, fields) in enumerate(runs):
        absent = sorted(absent_fields(schema, fields))
        stop = runs[i + 1][0] if i + 1 < len(runs) else len(paths)
        for index in range(start, stop):
            missing[paths[index]] = absent.copy()
    return paths, schema, missing


def scan(folder):
    paths, schema, _ = inspect_shards(folder)
    return pl.scan_parquet(
        paths,
        schema=schema,
        missing_columns="insert",
        hive_partitioning=False,
        cast_options=pl.ScanCastOptions(missing_struct_fields="insert"),
    )


def main():
    parser = argparse.ArgumentParser(
        description="Check local Parquet schemas for additive changes"
    )
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "--card",
        type=Path,
        help="Require exact top-level column names from a Hugging Face README",
    )
    args = parser.parse_args()
    try:
        paths, schema, missing = inspect_shards(args.folder, card=args.card)
    except (ValueError, OSError, pl.exceptions.PolarsError) as exc:
        parser.error(str(exc))
    print(f"{len(paths)} files, {len(schema)} distinct columns")
    for path, names in missing.items():
        if names:
            print(f"{path.name}: absent {names!r} (scan will insert nulls)")


if __name__ == "__main__":
    main()
