# ShardGuard

ShardGuard checks local Parquet shards for schema drift before loading rows.
It reports missing fields, rejects incompatible types and can check column
names against a Hugging Face dataset card. This is a read-only prototype.

## Quick start

Use Python 3.13 in PowerShell. The requirements include test and benchmark dependencies.

    python -m venv .venv
    .venv/Scripts/python -m pip install -r requirements.txt
    .venv/Scripts/python regressions.py
    .venv/Scripts/python demo.py
    .venv/Scripts/python shardguard.py C:/path/to/shards
    .venv/Scripts/python -m unittest -v

The CLI reports missing fields and exits 2 on schema conflicts or empty input.
In Python, use shardguard.scan(folder).collect() to read with null insertion.
Only use on a stable, flat folder of *.parquet files from one logical dataset
where absent columns are allowed. A rename looks like two different columns.
This does not infer the latest schema, check required fields, validate row
contents, or guarantee compatibility with other readers. Cost includes one
schema read per file. No files are rewritten. Resume ordinary Polars scans
to opt out.

## Validate Hugging Face column names

For the single-split overwrite reported in [#8789](https://github.com/huggingface/datasets/issues/8789)
and [#8608](https://github.com/huggingface/datasets/issues/8608), use the optional
PyYAML dependency (tested with 6.0.5) and point to one configuration:

    .venv/Scripts/python shardguard.py ./data --card ./README.md

Each file must have exactly the top-level names listed in dataset_info.features.
A mismatch exits with code 2 and reports card-only and file-only names for the
first offending shard. The card must have a YAML header within the first
1,048,576 characters. Types in the card, nested fields, split sizes, and file
patterns are not checked. Without --card the original additive behavior applies.
The Python equivalent is inspect_shards(folder, card=path).

## Offline regression library

Run all cases or pass an individual case ID.

    .venv/Scripts/python regressions.py
    .venv/Scripts/python regressions.py polars-27280
    .venv/Scripts/python regressions.py middle-column
    .venv/Scripts/python regressions.py hf-8789

| Case | Input and required result | Origin |
| --- | --- | --- |
| polars-27280 | A later file adds c. Keep its value and insert an earlier null. | [Closed request](https://github.com/pola-rs/polars/issues/27280) |
| middle-column | Only the middle file contains c. Preserve all three rows. | Local variation inspired by [last-partition proposal](https://github.com/pola-rs/polars/issues/29246) |
| hf-8789 | Accept original card, reject stale card after overwrite with both names in the diagnostic, accept corrected card. | [#8789](https://github.com/huggingface/datasets/issues/8789) and alias [hf-8608](https://github.com/huggingface/datasets/issues/8608) |

These are synthetic ShardGuard behavior tests on Polars 2.2.0, not checks
of current upstream issue status or performance. No network or Hub writes.
Each case gets a fresh temporary directory. Multiple IDs are allowed and
aliases are deduplicated. Exit codes are 0 for success, 1 for failed cases
(including missing dependencies), and 2 for unknown IDs.
To add a case, define a function taking a temporary directory in regressions.py,
raise AssertionError on unexpected behavior, and register it in CASES.

## Nested struct fields

    .venv/Scripts/python regressions.py duckdb-13976

Inspired by [DuckDB #13976](https://github.com/duckdb/duckdb/issues/13976),
this synthetic case runs through ShardGuard and Polars. It does not run DuckDB.
The scanner combines struct fields recursively by name, preserves null parents,
and inserts nulls for missing children. Diagnostics use dotted paths such as
other_data.y. Literal dots in field names can make those labels ambiguous.
Conflicting leaf types and changes within lists are rejected. A missing field
is different from a field with a conflicting physical type. The optional card
check still compares only top-level names. Omit scan() and use inspect_shards()
to review differences before reading any rows.

## Optional Rust footer reader on Windows x64

Python remains the default. On a fresh clone, use Rust 1.74 or newer with rustc and a working linker on PATH. An optional workspace-local stable GNU Rust installation
is under .rust (ignored, no global PATH change). To rebuild with that toolchain
and compare both modes, run from this directory in PowerShell:

    ./build-local.ps1
    .venv/Scripts/python benchmark.py
    $env:SHARDGUARD_ENGINE = "rust"
    .venv/Scripts/python regressions.py
    Remove-Item Env:SHARDGUARD_ENGINE

The last command restores the default. For one inspection use
inspect_shards(folder, engine="rust"). The helper reads local files in
order using up to four persistent workers, checks PAR1 markers and bounds, then sends
length-prefixed footer bytes to Python. Polars decodes a metadata-only
buffer. Schema merging, validation and row scans stay unchanged. Only
ordinary unencrypted Parquet files with footers up to 8 MiB are supported.
Use the default reader for larger metadata. Run against stable files only.
The binary is built from footers.rs with rustc and no external crates.

Benchmark workload: 256 synthetic local shards, 128 rows each, 12 initial
columns and two additions. One warmup and seven measured inspections per
mode, alternating order, with result equality checks. Includes process
startup but excludes fixture generation and row reads. Windows, Python
3.13.13, Polars 2.2.0, rustc 1.100.1. Paired median times in ms:

| Run | Python (range) | Rust-assisted (range) |
| --- | --- | --- |
| 1 | 403.44 (390.68–415.84) | 138.33 (131.27–148.20) |
| 2 | 102.26 (99.99–107.20) | 47.98 (44.12–57.84) |

Absolute timings varied substantially. These compare two complete metadata
paths, without isolating language, buffering or parallelism effects. They
do not predict cold-cache, remote-storage or training performance.

## Windows scaling check

Run .venv/Scripts/python scale.py from this folder with psutil 6.1.0,
the existing ShardGuard virtual environment and the compiled helper.
Each size uses a temporary directory of 128-row Parquet files with 12
Int64 columns. A thirteenth appears halfway through. Every scan checks
the schema, file order, count and missing fields against the fixture.
One warmup per engine precedes three measured runs in alternating order.
Workers start fresh. Elapsed seconds cover inspect_shards only. Peak MiB
is the highest sampled sum of worker and child resident memory, including
startup and checks. Sampling every ~25 ms may miss spikes or double-count
shared pages. The controller and fixture writer are excluded.

| Files | Engine | Seconds in run order | Median seconds | Peak MiB |
| --- | --- | --- | --- | --- |
| 1,000 | Python | 1.7330, 1.6566, 0.4792 | 1.6566 | 54.9 |
| 1,000 | Rust-assisted | 0.7810, 0.5355, 0.1921 | 0.5355 | 60.2 |
| 10,000 | Python | 5.7535, 13.0467, 11.1497 | 11.1497 | 94.7 |
| 10,000 | Rust-assisted | 4.3978, 5.7031, 4.4963 | 4.4963 | 102.7 |

Local Windows results only. The memory increase is consistent with retaining
per-file schemas. The original helper also created a thread for each file in batches
of four. A controlled fixed-worker comparison could isolate that cost.

## Fixed workers and repeated schemas

The current Rust helper assigns every fourth file to the same worker and
reads results in input order. Each worker waits for its footer to be consumed
before reading another. Both engines still inspect each file. Consecutive
equal schemas share one stored schema. Alternating schemas get less benefit.
Missing-field lists remain independent. Rebuild with ./build-local.ps1
before running python scale.py. Python remains the default.

A local three-way comparison used the same 10,000-file directory and
sampling method above, reversing variant order between trials. These are
historical measurements. The regular scaling script compares current engines.

| Rust reader | Seconds per measured trial | Median seconds | Peak sampled MiB |
| --- | --- | --- | --- |
| Original | 4.3911, 5.4932, 2.8599 | 4.3911 | 102.6 |
| Fixed workers | 3.9407, 3.1259, 3.7865 | 3.7865 | 102.4 |
| Fixed workers and shared schemas | 2.5972, 1.0084, 3.9072 | 2.5972 | 75.6 |

Two of three optimized trials finished under three seconds. This fixture
has only two consecutive schema groups. Results may differ on diverse data.
