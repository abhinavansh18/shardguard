"""Compatibility entry point for existing source checkouts."""

from shardguard_parquet import inspect_shards, main, scan

__all__ = ["inspect_shards", "main", "scan"]

if __name__ == "__main__":
    main()
