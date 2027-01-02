"""Checks what is read from footers, with files that Spark and PyArrow wrote."""

import base64
import io
import struct
import subprocess
import sys
import uuid
from datetime import date, time
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import pyarrow.parquet.encryption as pe
import pytest

from tablesleuth.services.parquet import footer as footer_module
from tablesleuth.services.parquet import isolated
from tablesleuth.services.parquet.footer import UnreadableError, describe, read_footer
from tablesleuth.services.parquet.isolated import describe_safely

TABLES = Path(__file__).resolve().parent.parent / "fixtures" / "tables"


def _read(data):
    return read_footer(pa.BufferReader(data), len(data))


def _describe(data, group=None):
    with TemporaryDirectory() as folder:
        return describe(_read(data), len(data), group, folder)


def _write(table, **options):
    file = io.BytesIO()
    pq.write_table(table, file, **options)
    return file.getvalue()


def _columns(table, group=None, **options):
    found = _describe(_write(table, **options), group)
    return {each.path: each for each in found.columns}


def test_every_file_from_spark_matches_its_rows():
    files = list(TABLES.rglob("*.parquet"))
    assert len(files) > 100
    for path in files:
        found = _describe(path.read_bytes())
        groups, columns = found.row_groups, found.columns
        rows = pq.read_table(io.BytesIO(path.read_bytes()))
        assert sum(group.rows for group in groups) == len(rows)
        assert sum(each.bytes for each in columns) == sum(group.bytes for group in groups)
        for column in columns:
            if "." in column.path or column.path not in rows.column_names:
                continue
            values = rows[column.path]
            if column.nulls is not None:
                assert column.nulls == values.null_count
            if column.type == "INT64" and column.smallest is not None:
                limits = pc.min_max(values).as_py()
                assert (column.smallest, column.largest) == (
                    str(limits["min"]),
                    str(limits["max"]),
                )


def test_values_are_written_for_people():
    table = pa.table(
        {
            "unsigned": pa.array([3, 2**63 + 5], pa.uint64()),
            "small": pa.array([Decimal("1.50"), Decimal("-2.25")], pa.decimal128(10, 2)),
            "binary": [b"\xff\x00", b"a"],
            "text": ["b", "a" * 300],
            "day": [date(2026, 1, 2), date(1, 1, 1)],
            "clock": pa.array([time(1, 2), time(3, 4, 5)], pa.time32("ms")),
            "nanos": pa.array([1_500_000_001, 0], pa.timestamp("ns")),
            "zoned": pa.array([0, 1_000_000], pa.timestamp("us", "UTC")),
            "half": pa.array([1.5, -2.0], pa.float16()),
            "id": pa.array([uuid.UUID(int=5).bytes] * 2, pa.uuid()),
        }
    )
    found = _columns(table)
    assert {name: (each.type, each.smallest, each.largest) for name, each in found.items()} == {
        "unsigned": ("UInt64", "3", "9223372036854775813"),
        "small": ("Decimal(10, 2)", "-2.25", "1.50"),
        "binary": ("BYTE_ARRAY", "0x61", "0xff00"),
        "text": ("String", "a" * 200 + "…", "b"),
        "day": ("Date", "0001-01-01", "2026-01-02"),
        "clock": ("Time (milliseconds, no time zone)", "01:02:00.000", "03:04:05.000"),
        "nanos": (
            "Timestamp (nanoseconds, no time zone)",
            "1970-01-01 00:00:00.000000000",
            "1970-01-01 00:00:01.500000001",
        ),
        "zoned": (
            "Timestamp (microseconds, UTC)",
            "1970-01-01 00:00:00.000000 UTC",
            "1970-01-01 00:00:01.000000 UTC",
        ),
        "half": ("Float16", "-2.0", "1.5"),
        "id": ("UUID", str(uuid.UUID(int=5)), str(uuid.UUID(int=5))),
    }
    assert found["small"].physical_type == "FIXED_LEN_BYTE_ARRAY"


def test_a_date_that_python_does_not_have():
    late = pa.array([20_000_000, 0], pa.int32()).cast(pa.date32())
    column = _columns(pa.table({"day": late}))["day"]
    assert column.smallest == "1970-01-01"
    assert "20000000" in column.largest


def test_one_row_group_or_all():
    table = pa.table({"a": [1, 2, None, 9], "s": pa.array([{"x": 1}] * 4)})
    whole = _columns(table, row_group_size=2)
    assert (whole["a"].smallest, whole["a"].largest, whole["a"].nulls) == ("1", "9", 1)
    assert whole["s.x"].values == 4
    second = _columns(table, group=1, row_group_size=2)["a"]
    assert (second.smallest, second.largest, second.values) == ("9", "9", 2)


def test_limits_are_unknown_when_a_part_does_not_say():
    # No row group with only nulls has limits, but nothing is missing there.
    nulls = _columns(pa.table({"a": pa.array([1, 2, None, None])}), row_group_size=2)["a"]
    assert (nulls.smallest, nulls.largest, nulls.nulls) == ("1", "2", 2)

    table = pa.table({"a": [1, 2]})
    with_limits, without = _write(table), _write(table, write_statistics=False)
    column = _columns(table, write_statistics=False)["a"]
    assert (column.smallest, column.largest, column.nulls) == (None, None, None)
    # The same for a file where only one row group has them.
    metadata = pq.read_metadata(io.BytesIO(with_limits))
    metadata.append_row_groups(pq.read_metadata(io.BytesIO(without)))
    file = io.BytesIO()
    metadata.write_metadata_file(file)
    mixed = _describe(file.getvalue()).columns[0]
    assert (mixed.smallest, mixed.nulls, mixed.values) == (None, None, 4)


def test_a_file_without_rows():
    column = _columns(pa.table({"a": pa.array([], pa.int64())}))["a"]
    assert (column.path, column.values, column.smallest) == ("a", 0, None)


def test_the_order_of_a_row_group():
    order = [pq.SortingColumn(1, descending=True), pq.SortingColumn(0)]
    data = _write(pa.table({"a": [1], "b": [2]}), sorting_columns=order)
    assert _describe(data).row_groups[0].sorted_by == ["b descending", "a ascending"]


def test_a_footer_larger_than_the_first_read():
    table = pa.table({f"column_{index}": [index] for index in range(2000)})
    data = _write(table)
    assert struct.unpack("<I", data[-8:-4])[0] > 64 * 1024
    assert len(_describe(data).columns) == 2000


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"", "not a whole Parquet file"),
        (b"PAR1", "not a whole Parquet file"),
        (b"a,b\n1,2\n" * 10, "not a whole Parquet file"),
        (b"PAR1\xff\xff\xff\xffPAR1", "not a whole Parquet file"),
        (b"PAR1" + b"x" * 50 + b"\x32\x00\x00\x00PAR1", "can't be read"),
        (_write(pa.table({"a": [1]}))[:-20], "not a whole Parquet file"),
    ],
)
def test_other_and_damaged_files_are_refused(data, message):
    with pytest.raises(UnreadableError, match=message):
        _describe(data)


class _NoKms(pe.KmsClient):
    """Keeps the keys in the file itself, which is enough to write one."""

    def wrap_key(self, key_bytes, master_key_identifier):
        return base64.b64encode(key_bytes)

    def unwrap_key(self, wrapped_key, master_key_identifier):
        return base64.b64decode(wrapped_key)


def _write_encrypted(plaintext_footer):
    settings = pe.EncryptionConfiguration(
        footer_key="f", column_keys={"k": ["secret"]}, plaintext_footer=plaintext_footer
    )
    properties = pe.CryptoFactory(lambda _: _NoKms()).file_encryption_properties(
        pe.KmsConnectionConfig(), settings
    )
    table = pa.table({"secret": [1], "open": [2]})
    file = io.BytesIO()
    with pq.ParquetWriter(file, table.schema, encryption_properties=properties) as writer:
        writer.write_table(table)
    return file.getvalue()


@pytest.mark.parametrize("plaintext_footer", [False, True])
def test_an_encrypted_file_is_refused(plaintext_footer):
    with pytest.raises(UnreadableError, match="is encrypted"):
        _describe(_write_encrypted(plaintext_footer))


def test_a_file_that_ends_the_process_only_ends_the_helper():
    # Without its signature, nothing tells that PyArrow will abort.
    footer = _read(_write_encrypted(plaintext_footer=True))[:-28]
    good = _read(_write(pa.table({"a": [1, 2]})))
    assert describe_safely(good, 1000, None).rows == 2
    with pytest.raises(UnreadableError, match="can't be read"):
        describe_safely(footer, 1000, None)
    assert describe_safely(good, 1000, None).rows == 2
    # What the helper refuses by itself still says why.
    with pytest.raises(UnreadableError, match="is encrypted"):
        describe_safely(good + b"x" * 28, 1000, None)


def test_nobody_waits_long_for_the_helper(monkeypatch):
    good = _read(_write(pa.table({"a": [1, 2]})))
    monkeypatch.setattr(isolated, "WAIT_SECONDS", 0.05)
    with isolated._helper._lock, pytest.raises(UnreadableError, match="Try again"):
        describe_safely(good, 1000, None)
    assert describe_safely(good, 1000, None).rows == 2


def test_a_huge_footer_is_not_read(monkeypatch):
    monkeypatch.setattr(footer_module, "_LARGEST", 10)
    with pytest.raises(UnreadableError, match="larger than"):
        _read(_write(pa.table({"a": [1]})))


def test_the_helper_starts_without_the_rest_of_the_application():
    code = (
        "import sys, tablesleuth.services.parquet.isolated;"
        "print({'boto3', 'pyiceberg', 'sqlalchemy', 'fastapi'} & set(sys.modules))"
    )
    # The same Python with fixed code.
    found = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert found.stdout.strip() == "set()"


def test_a_footer_that_takes_too_long_is_given_up_on(monkeypatch):
    good = _read(_write(pa.table({"a": [1, 2]})))
    with monkeypatch.context() as patch:
        patch.setattr(isolated, "SECONDS", 0)
        with pytest.raises(UnreadableError, match="can't be read"):
            describe_safely(good, 1000, None)
    assert describe_safely(good, 1000, None).rows == 2
