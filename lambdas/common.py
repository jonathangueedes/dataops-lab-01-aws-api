"""Shared utilities for the event-driven ETL Lambdas."""

from __future__ import annotations

import csv
import io
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from parquet_writer import encode_utf8_parquet

NULL_TOKENS = {"", "null", "none", "nan", "na", "n/a", "undefined"}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def table_name_from_key(key: str) -> str:
    stem = Path(key).name
    if "." in stem:
        stem = stem.rsplit(".", 1)[0]
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", stem).strip("_").lower()
    return cleaned or "table"


def to_dynamodb_item(data: dict) -> dict:
    item = {}
    for key, value in data.items():
        if value is None:
            continue
        if isinstance(value, bool):
            item[key] = {"BOOL": value}
        elif isinstance(value, (int, float)):
            item[key] = {"N": str(value)}
        elif isinstance(value, (list, dict)):
            item[key] = {"S": json.dumps(value, default=str)}
        else:
            item[key] = {"S": str(value)}
    return item


def from_dynamodb_item(item: dict) -> dict:
    data = {}
    for key, value in item.items():
        if "S" in value:
            data[key] = value["S"]
        elif "N" in value:
            number = value["N"]
            data[key] = int(number) if number.lstrip("-").isdigit() else float(number)
        elif "BOOL" in value:
            data[key] = value["BOOL"]
        else:
            data[key] = next(iter(value.values()), None)
    return data


def _clean_with_stdlib(data: bytes) -> dict:
    text = data.decode("utf-8-sig")
    reader = csv.reader(io.StringIO(text))
    try:
        raw_headers = next(reader)
    except StopIteration as exc:
        raise ValueError("empty CSV file") from exc

    headers = [header.strip() for header in raw_headers]
    if not headers or any(not header for header in headers):
        raise ValueError("CSV must have non-empty headers")
    if len(set(headers)) != len(headers):
        raise ValueError("CSV headers must be unique")

    rows_in = 0
    dropped_missing = 0
    dropped_duplicates = 0
    seen = set()
    cleaned_rows = []

    for raw_row in reader:
        rows_in += 1
        if len(raw_row) != len(headers):
            dropped_missing += 1
            continue
        values = [value.strip() if isinstance(value, str) else value for value in raw_row]
        if any(value is None or str(value).lower() in NULL_TOKENS for value in values):
            dropped_missing += 1
            continue
        row_key = tuple(values)
        if row_key in seen:
            dropped_duplicates += 1
            continue
        seen.add(row_key)
        cleaned_rows.append(values)

    if not cleaned_rows:
        raise ValueError("no valid rows remain after cleaning")

    data = encode_utf8_parquet(headers, cleaned_rows)
    return {
        "data": data,
        "rows_in": rows_in,
        "rows_out": len(cleaned_rows),
        "rows_dropped": dropped_missing + dropped_duplicates,
        "rows_dropped_missing": dropped_missing,
        "rows_dropped_duplicates": dropped_duplicates,
        "columns": headers,
        "engine": "stdlib-parquet",
    }


def _clean_with_pandas(data: bytes) -> dict:
    import pandas as pd

    frame = pd.read_csv(
        io.BytesIO(data),
        dtype=str,
        keep_default_na=False,
        encoding="utf-8-sig",
    )
    frame.columns = [str(column).strip() for column in frame.columns]
    if any(not column for column in frame.columns) or len(set(frame.columns)) != len(frame.columns):
        raise ValueError("CSV must have non-empty unique headers")

    rows_in = len(frame)
    for column in frame.columns:
        frame[column] = frame[column].map(
            lambda value: value.strip() if isinstance(value, str) else value
        )
        frame[column] = frame[column].mask(
            frame[column].astype(str).str.lower().isin(NULL_TOKENS), None
        )

    frame = frame.dropna(how="any")
    dropped_missing = rows_in - len(frame)
    before_dedup = len(frame)
    frame = frame.drop_duplicates()
    dropped_duplicates = before_dedup - len(frame)

    if frame.empty:
        raise ValueError("no valid rows remain after cleaning")

    columns = [str(column) for column in frame.columns]
    rows = [
        [str(value) for value in row]
        for row in frame.itertuples(index=False, name=None)
    ]
    data = encode_utf8_parquet(columns, rows)
    return {
        "data": data,
        "rows_in": rows_in,
        "rows_out": len(frame),
        "rows_dropped": dropped_missing + dropped_duplicates,
        "rows_dropped_missing": dropped_missing,
        "rows_dropped_duplicates": dropped_duplicates,
        "columns": columns,
        "engine": "pandas-parquet",
    }


def _clean_with_duckdb(data: bytes) -> dict:
    import duckdb

    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "input.csv"
        target = Path(tmp) / "clean.parquet"
        source.write_bytes(data)

        connection = duckdb.connect()
        connection.execute(
            "CREATE TABLE raw AS SELECT * FROM read_csv("
            f"'{source.as_posix()}', header=true, all_varchar=true, normalize_names=false)"
        )
        columns = [row[0] for row in connection.execute("DESCRIBE raw").fetchall()]
        if not columns or any(not column.strip() for column in columns) or len(set(columns)) != len(columns):
            raise ValueError("CSV must have non-empty unique headers")

        quoted = ['"' + column.replace('"', '""') + '"' for column in columns]
        trimmed = ", ".join(f"trim({column}) AS {column}" for column in quoted)
        connection.execute(f"CREATE TABLE trimmed AS SELECT {trimmed} FROM raw")

        null_list = ", ".join("'" + token + "'" for token in sorted(NULL_TOKENS))
        conditions = " AND ".join(
            f"({column} IS NOT NULL AND trim(CAST({column} AS VARCHAR)) <> '' "
            f"AND lower(trim(CAST({column} AS VARCHAR))) NOT IN ({null_list}))"
            for column in quoted
        )
        connection.execute(
            f"CREATE TABLE clean AS SELECT DISTINCT * FROM trimmed WHERE {conditions}"
        )

        rows_in = connection.execute("SELECT count(*) FROM raw").fetchone()[0]
        rows_out = connection.execute("SELECT count(*) FROM clean").fetchone()[0]
        if rows_out == 0:
            raise ValueError("no valid rows remain after cleaning")
        connection.execute(
            f"COPY clean TO '{target.as_posix()}' (FORMAT PARQUET)"
        )
        return {
            "data": target.read_bytes(),
            "rows_in": rows_in,
            "rows_out": rows_out,
            "rows_dropped": rows_in - rows_out,
            "rows_dropped_missing": None,
            "rows_dropped_duplicates": None,
            "columns": columns,
            "engine": "duckdb-parquet",
        }


def clean_csv_bytes(data: bytes) -> dict:
    """Clean CSV and return Parquet bytes using DuckDB, then pandas, then stdlib.

    The embedded AWS Emulator Lambda runtime is CPython 3.12 without native
    packages such as duckdb/pandas/pyarrow, so the stdlib path (with the pure
    Python Parquet writer in parquet_writer.py) is the active one locally. On real
    AWS, attach a layer/container with DuckDB or pandas and the handler uses it
    automatically.
    """
    try:
        import duckdb  # noqa: F401
    except ImportError:
        duckdb = None
    if duckdb is not None:
        return _clean_with_duckdb(data)

    try:
        import pandas  # noqa: F401
    except ImportError:
        pandas = None
    if pandas is not None:
        return _clean_with_pandas(data)

    return _clean_with_stdlib(data)
