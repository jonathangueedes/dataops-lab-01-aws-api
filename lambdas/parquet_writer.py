"""Minimal pure-Python Parquet writer for UTF-8 string tables.

The embedded AWS Emulator Lambda runtime is CPython 3.12 with no native
packages (pyarrow/duckdb/pandas) and no ctypes, so this module writes a valid
Parquet file using only the standard library.

It writes a deliberately small subset of the format:
- one row group;
- one uncompressed PLAIN data page per column;
- REQUIRED BYTE_ARRAY columns annotated as UTF8/STRING.

That is enough for the bronze layer of this lab and is readable by PyArrow,
DuckDB, pandas, Spark, Trino, and Athena. When DuckDB or pandas is available
on a real AWS Lambda layer/container, those engines are used instead.
"""

from __future__ import annotations

import struct

# Thrift compact protocol type ids.
_CT_STOP = 0
_CT_I16 = 4
_CT_I32 = 5
_CT_I64 = 6
_CT_BINARY = 8
_CT_LIST = 9
_CT_STRUCT = 12

# Parquet enums used by this writer.
_TYPE_BYTE_ARRAY = 6
_REPETITION_REQUIRED = 0
_CONVERTED_UTF8 = 0
_ENCODING_PLAIN = 0
_ENCODING_RLE = 3
_CODEC_UNCOMPRESSED = 0
_PAGE_DATA_PAGE = 0


class _CompactWriter:
    """Encode the subset of Thrift compact protocol needed by Parquet."""

    def __init__(self) -> None:
        self.data = bytearray()

    def varint(self, value: int) -> None:
        if value < 0:
            raise ValueError("varint requires a non-negative value")
        while True:
            byte = value & 0x7F
            value >>= 7
            if value:
                self.data.append(byte | 0x80)
            else:
                self.data.append(byte)
                return

    def zigzag(self, value: int, bits: int) -> None:
        low = -(1 << (bits - 1))
        high = 1 << (bits - 1)
        if not low <= value < high:
            raise ValueError(f"value {value} does not fit in i{bits}")
        encoded = ((value << 1) ^ (value >> (bits - 1))) & ((1 << bits) - 1)
        self.varint(encoded)

    def i16(self, value: int) -> None:
        self.zigzag(value, 16)

    def i32(self, value: int) -> None:
        self.zigzag(value, 32)

    def i64(self, value: int) -> None:
        self.zigzag(value, 64)

    def binary(self, value: bytes) -> None:
        self.varint(len(value))
        self.data.extend(value)

    def string(self, value: str) -> None:
        self.binary(value.encode("utf-8"))

    def field(self, last_id: int, field_id: int, field_type: int) -> int:
        delta = field_id - last_id
        if 0 < delta <= 15:
            self.data.append((delta << 4) | field_type)
        else:
            self.data.append(field_type)
            self.zigzag(field_id, 16)
        return field_id

    def list_header(self, size: int, element_type: int) -> None:
        if size <= 14:
            self.data.append((size << 4) | element_type)
        else:
            self.data.append(0xF0 | element_type)
            self.varint(size)

    def struct_end(self) -> None:
        self.data.append(_CT_STOP)


def _logical_string_type() -> bytes:
    """LogicalType union with field 1 = empty StringType struct."""
    writer = _CompactWriter()
    writer.field(0, 1, _CT_STRUCT)
    writer.data.append(_CT_STOP)
    writer.struct_end()
    return bytes(writer.data)


def _schema_root(num_columns: int) -> bytes:
    writer = _CompactWriter()
    last = 0
    last = writer.field(last, 4, _CT_BINARY)
    writer.string("schema")
    last = writer.field(last, 5, _CT_I32)
    writer.i32(num_columns)
    writer.struct_end()
    return bytes(writer.data)


def _schema_leaf(name: str) -> bytes:
    writer = _CompactWriter()
    last = 0
    last = writer.field(last, 1, _CT_I32)
    writer.i32(_TYPE_BYTE_ARRAY)
    last = writer.field(last, 3, _CT_I32)
    writer.i32(_REPETITION_REQUIRED)
    last = writer.field(last, 4, _CT_BINARY)
    writer.string(name)
    last = writer.field(last, 6, _CT_I32)
    writer.i32(_CONVERTED_UTF8)
    last = writer.field(last, 10, _CT_STRUCT)
    writer.data.extend(_logical_string_type())
    writer.struct_end()
    return bytes(writer.data)


def _page_header(num_values: int, page_size: int) -> bytes:
    data_header = _CompactWriter()
    last = 0
    last = data_header.field(last, 1, _CT_I32)
    data_header.i32(num_values)
    last = data_header.field(last, 2, _CT_I32)
    data_header.i32(_ENCODING_PLAIN)
    last = data_header.field(last, 3, _CT_I32)
    data_header.i32(_ENCODING_RLE)
    last = data_header.field(last, 4, _CT_I32)
    data_header.i32(_ENCODING_RLE)
    data_header.struct_end()

    writer = _CompactWriter()
    last = 0
    last = writer.field(last, 1, _CT_I32)
    writer.i32(_PAGE_DATA_PAGE)
    last = writer.field(last, 2, _CT_I32)
    writer.i32(page_size)
    last = writer.field(last, 3, _CT_I32)
    writer.i32(page_size)
    last = writer.field(last, 5, _CT_STRUCT)
    writer.data.extend(data_header.data)
    writer.struct_end()
    return bytes(writer.data)


def _column_metadata(
    name: str, num_values: int, total_size: int, data_page_offset: int
) -> bytes:
    writer = _CompactWriter()
    last = 0
    last = writer.field(last, 1, _CT_I32)
    writer.i32(_TYPE_BYTE_ARRAY)
    last = writer.field(last, 2, _CT_LIST)
    writer.list_header(1, _CT_I32)
    writer.i32(_ENCODING_PLAIN)
    last = writer.field(last, 3, _CT_LIST)
    writer.list_header(1, _CT_BINARY)
    writer.string(name)
    last = writer.field(last, 4, _CT_I32)
    writer.i32(_CODEC_UNCOMPRESSED)
    last = writer.field(last, 5, _CT_I64)
    writer.i64(num_values)
    last = writer.field(last, 6, _CT_I64)
    writer.i64(total_size)
    last = writer.field(last, 7, _CT_I64)
    writer.i64(total_size)
    last = writer.field(last, 9, _CT_I64)
    writer.i64(data_page_offset)
    writer.struct_end()
    return bytes(writer.data)


def _column_chunk(metadata: bytes) -> bytes:
    writer = _CompactWriter()
    last = 0
    last = writer.field(last, 2, _CT_I64)
    writer.i64(0)
    last = writer.field(last, 3, _CT_STRUCT)
    writer.data.extend(metadata)
    writer.struct_end()
    return bytes(writer.data)


def _row_group(
    chunks: list[bytes],
    total_size: int,
    num_rows: int,
    file_offset: int,
) -> bytes:
    writer = _CompactWriter()
    last = 0
    last = writer.field(last, 1, _CT_LIST)
    writer.list_header(len(chunks), _CT_STRUCT)
    for chunk in chunks:
        writer.data.extend(chunk)
    last = writer.field(last, 2, _CT_I64)
    writer.i64(total_size)
    last = writer.field(last, 3, _CT_I64)
    writer.i64(num_rows)
    last = writer.field(last, 5, _CT_I64)
    writer.i64(file_offset)
    last = writer.field(last, 6, _CT_I64)
    writer.i64(total_size)
    last = writer.field(last, 7, _CT_I16)
    writer.i16(0)
    writer.struct_end()
    return bytes(writer.data)


def _file_metadata(
    schema: list[bytes],
    num_rows: int,
    row_groups: list[bytes],
    created_by: str,
) -> bytes:
    writer = _CompactWriter()
    last = 0
    # The Parquet spec recommends always writing version 1 for compatibility.
    last = writer.field(last, 1, _CT_I32)
    writer.i32(1)
    last = writer.field(last, 2, _CT_LIST)
    writer.list_header(len(schema), _CT_STRUCT)
    for element in schema:
        writer.data.extend(element)
    last = writer.field(last, 3, _CT_I64)
    writer.i64(num_rows)
    last = writer.field(last, 4, _CT_LIST)
    writer.list_header(len(row_groups), _CT_STRUCT)
    for row_group in row_groups:
        writer.data.extend(row_group)
    last = writer.field(last, 6, _CT_BINARY)
    writer.string(created_by)
    writer.struct_end()
    return bytes(writer.data)


def encode_utf8_parquet(columns: list[str], rows: list[list[str]]) -> bytes:
    """Encode a table of non-null UTF-8 strings as a valid Parquet file."""
    headers = [str(column) for column in columns]
    if not headers:
        raise ValueError("at least one column is required")
    if any(not header for header in headers):
        raise ValueError("column names must be non-empty")
    if len(set(headers)) != len(headers):
        raise ValueError("column names must be unique")

    table_rows = [list(row) for row in rows]
    if not table_rows:
        raise ValueError("at least one row is required")
    for row in table_rows:
        if len(row) != len(headers):
            raise ValueError("row width does not match column count")

    num_rows = len(table_rows)
    output = bytearray(b"PAR1")
    schema = [_schema_root(len(headers))]
    schema.extend(_schema_leaf(header) for header in headers)

    chunks: list[bytes] = []
    total_size = 0
    row_group_offset = len(output)
    for index, header in enumerate(headers):
        page = bytearray()
        for row in table_rows:
            value = row[index]
            if value is None:
                raise ValueError("Parquet writer does not support null values")
            raw = value if isinstance(value, bytes) else str(value).encode("utf-8")
            page.extend(struct.pack("<I", len(raw)))
            page.extend(raw)
        page_bytes = bytes(page)
        header_bytes = _page_header(num_rows, len(page_bytes))
        page_offset = len(output)
        output.extend(header_bytes)
        output.extend(page_bytes)
        column_size = len(header_bytes) + len(page_bytes)
        total_size += column_size
        metadata = _column_metadata(header, num_rows, column_size, page_offset)
        chunks.append(_column_chunk(metadata))

    row_group = _row_group(chunks, total_size, num_rows, row_group_offset)
    footer = _file_metadata(
        schema,
        num_rows,
        [row_group],
        "dataops-lab-01 parquet_writer version 1.0",
    )
    output.extend(footer)
    output.extend(struct.pack("<I", len(footer)))
    output.extend(b"PAR1")
    return bytes(output)
