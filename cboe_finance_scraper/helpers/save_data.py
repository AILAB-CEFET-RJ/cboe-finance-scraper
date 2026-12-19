"""Unsafe legacy writers fail before reading or modifying any data."""


def save_to_mysql(*args, **kwargs):
    raise RuntimeError('Whole-day SQL append retired. Collector v2 persists individual records in SQLite.')


def save_to_df(*args, **kwargs):
    raise RuntimeError('Non-idempotent consolidation retired. Existing Parquet files are preserved.')
