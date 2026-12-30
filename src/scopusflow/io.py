"""Save a record set to disk and read it back.

These are the twins of the R package's ``write_scopus_records()`` and
``read_scopus_records()``. The file extension selects the format. Parquet keeps
the provenance a harvest carries in its ``attrs``, so a baseline saved this way
still writes its own search record when it is read back. CSV is portable plain
text and keeps the columns only. Both formats are read back with the record
schema imposed.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pandas as pd

from ._provenance import json_safe
from .fetch import _CHECKPOINT_INTEGER, _CHECKPOINT_TEXT, _as_whole_numbers
from .records import EXTENDED_COLUMNS, RECORD_COLUMNS, _found_columns

__all__ = ["write_records", "read_records"]

#: The parquet schema-metadata key the provenance block is stored under.
_METADATA_KEY = b"scopusflow"

#: The key pandas 2.1 and later store ``attrs`` under, read when a file was
#: written by ``DataFrame.to_parquet`` and carries no block of scopusflow's own.
_PANDAS_ATTRS_KEY = b"PANDAS_ATTRS"

#: The layout version of the provenance block.
_SCHEMA = 1

_FORMATS = {".parquet": "parquet", ".csv": "csv"}

#: Every column a record set can have.
_KNOWN_COLUMNS = {*RECORD_COLUMNS, "authkeywords", *EXTENDED_COLUMNS, "abstract"}

#: A whole number as text, with any white space that ``float()`` strips from an
#: ASCII string. ``\s`` also matches the separators U+001C to U+001F, on which
#: ``float()`` stops.
_WHOLE_NUMBER = re.compile(r"[\t-\r ]*[+-]?[0-9]+[\t-\r ]*")


def _check_record_columns(columns, name: str, advice: str = "") -> None:
    """Refuse an input with no column of a record set. One column is enough,
    since a table written elsewhere may lack the rest. ``advice`` ends the
    message."""
    if not _KNOWN_COLUMNS.isdisjoint(columns):
        return
    raise ValueError(
        f"{name} must have record columns such as scopus_id, doi or title. "
        + _found_columns(columns) + advice
    )


def _format(path) -> str:
    """The format ``path`` names by its extension, after checking the path."""
    if isinstance(path, bytes) or not isinstance(path, (str, os.PathLike)):
        raise ValueError("path must be a single non-empty file path.")
    if not str(path).strip():
        raise ValueError("path must be a single non-empty file path.")
    suffix = Path(path).suffix.lower()
    if suffix not in _FORMATS:
        raise ValueError(
            f"Unsupported file extension '{suffix}'. Use '.parquet' or '.csv'."
        )
    return _FORMATS[suffix]


def _pyarrow():
    """pyarrow and its parquet module, or an ImportError that says how to get
    them. pyarrow is optional, since CSV needs nothing beyond pandas."""
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise ImportError(
            "Reading and writing parquet needs pyarrow. Install it with "
            'pip install "scopusflow[parquet]", or use a .csv path, which keeps '
            "the columns but not the provenance."
        ) from exc
    return pa, pq


def write_records(records: pd.DataFrame, path) -> pd.DataFrame:
    """Save a record set, choosing the format from the file extension.

    A ``.parquet`` file keeps the provenance in ``records.attrs``: the plan,
    the retrieval time, the per-cell totals, the paging mode, the software
    version and any merge record, all of which
    [`scopus_search_report`][scopusflow.report.scopus_search_report] reads
    back. They are stored as a JSON block under the ``scopusflow`` key of the
    file's schema metadata, so they survive whatever the pandas version. pandas
    1.5 to 2.0 drop ``attrs`` when writing parquet, and later versions keep
    them under a key of their own. Attributes set by hand as a ``SearchPlan``,
    a ``datetime`` or a DataFrame are written in the JSON forms
    [`fetch_plan`][scopusflow.fetch.fetch_plan] uses, and the frame passed in
    is left as it was. Parquet needs pyarrow, which the ``parquet`` extra
    installs.

    A ``.csv`` file is portable plain text, written with LF line endings on
    every platform, and holds the columns only. Save a baseline you will
    compare against later as parquet, so that it keeps the record of how it
    was retrieved.

    Parameters
    ----------
    records:
        A record frame, such as [`fetch_plan`][scopusflow.fetch.fetch_plan]
        returns.
    path:
        The file to write, ending in ``.parquet`` or ``.csv``. It is written
        at exactly this path, and its directory must already exist.

    Returns
    -------
    pandas.DataFrame
        ``records``, unchanged.

    Raises
    ------
    ValueError
        When ``records`` has none of the columns of a record set, which
        [`read_records`][scopusflow.io.read_records] would refuse.

    Examples
    --------
    >>> import tempfile, pathlib
    >>> import scopusflow as sf
    >>> path = pathlib.Path(tempfile.mkdtemp()) / "baseline.csv"
    >>> _ = sf.write_records(sf.example_records(), path)
    >>> len(sf.read_records(path))
    138
    """
    if not isinstance(records, pd.DataFrame):
        raise ValueError("records must be a record frame.")
    _check_record_columns(records.columns, "records")
    fmt = _format(path)
    if fmt == "csv":
        records.to_csv(path, index=False, lineterminator="\n")
        return records
    pa, pq = _pyarrow()
    safe = json_safe(records.attrs)
    block = json.dumps({"schema": _SCHEMA, "attrs": safe}, allow_nan=False)
    # Recent pyarrow copies attrs into its own pandas metadata, and warns and
    # drops them when they are not JSON. A shallow copy carrying the safe form
    # gives it something it can write and leaves the caller's frame alone.
    shallow = records.copy(deep=False)
    shallow.attrs = safe
    table = pa.Table.from_pandas(shallow, preserve_index=False)
    metadata = dict(table.schema.metadata or {})
    metadata[_METADATA_KEY] = block.encode("utf-8")
    pq.write_table(table.replace_schema_metadata(metadata), path)
    return records


def _stored_attrs(metadata, restored: dict, path) -> dict:
    """The provenance a parquet file holds, or ``{}``.

    scopusflow's own block comes first. A file written elsewhere may carry the
    ``attrs`` recent pyarrow restores by itself (``restored``) or those pandas
    stores under its own key, and those are returned as they are.
    """
    metadata = metadata or {}
    raw = metadata.get(_METADATA_KEY)
    if raw is None:
        if restored:
            return dict(restored)
        pandas_attrs = metadata.get(_PANDAS_ATTRS_KEY)
        return dict(json.loads(pandas_attrs)) if pandas_attrs else {}
    stored = json.loads(raw)
    schema = stored.get("schema")
    if schema != _SCHEMA:
        raise ValueError(
            f"{path} records its provenance under schema {schema!r}, and this "
            f"version of scopusflow reads schema {_SCHEMA} only."
        )
    return dict(stored.get("attrs") or {})


def _check_utf8(path) -> None:
    """Refuse a file that is not UTF-8, such as one that spreadsheet software
    saved in a Windows encoding. The error Python raises for it names a byte
    and its position, and not what to do. The R twin writes the same message."""
    try:
        with open(path, encoding="utf-8") as lines:
            for _ in lines:
                pass
    except UnicodeDecodeError as exc:
        raise ValueError(
            "The file must be encoded as UTF-8. Save it again in that encoding, "
            "which spreadsheet software may list as 'CSV UTF-8'."
        ) from exc


def _long_number(text: str) -> bool:
    """Whether ``text`` is a whole number of 2**53 or more. A float does not
    hold every whole number from there on, so two long identifiers read as
    floats could become equal."""
    return bool(_WHOLE_NUMBER.fullmatch(text)) and abs(float(text)) >= 2**53


def _keep_long_numbers(frame: pd.DataFrame, path, **options) -> pd.DataFrame:
    """``frame`` with each added column that holds a long whole number as the
    text in the file, unless pandas read the whole column as integers.

    One missing value or one decimal turns the column into floats, and past the
    range of 64 bits pandas gives text, in which a missing value can be ``""``,
    or Python integers. The R twin keeps every such column as text.
    ``options`` are those the frame was read with.
    """
    added = [column for column in frame.columns if column not in _KNOWN_COLUMNS
             and not pd.api.types.is_integer_dtype(frame[column].dtype)]
    if added:
        text = pd.read_csv(path, dtype="string", **options)
        for column in added:
            if any(_long_number(value) for value in text[column].dropna()):
                frame[column] = text[column].array
    return frame


def _read_csv(path) -> pd.DataFrame:
    """Read a record table from CSV, the record columns as the text in the file
    but for the whole numbers of the schema.

    An empty field is missing, and so is ``NA``, which the R twin writes for a
    missing value. pandas would by default also read ``None``, ``null``, ``nan``
    and ``N/A`` as missing, each of which can be a title. A column the user
    added takes the type pandas infers, unless that would lose the last digits
    of a long whole number.
    """
    _check_utf8(path)
    # The header is read and checked first, because the rows of a file
    # separated by another character need not parse at all.
    try:
        header = list(pd.read_csv(path, nrows=0).columns)
    except pd.errors.EmptyDataError:
        header = []
    advice = " Its fields must be separated by commas." if len(header) == 1 else ""
    _check_record_columns(header, "The file", advice)
    numbers = ("entry_number", *_CHECKPOINT_INTEGER)
    text = {column: "string" for column in _KNOWN_COLUMNS.intersection(header).difference(numbers)}
    missing = {"keep_default_na": False, "na_values": ["", "NA"]}
    frame = pd.read_csv(path, dtype=text, **missing)
    return _as_whole_numbers(_keep_long_numbers(frame, path, **missing))


def read_records(path) -> pd.DataFrame:
    """Read a record set saved by
    [`write_records`][scopusflow.io.write_records].

    Both formats come back with the record schema imposed: the text columns,
    ``scopus_id`` among them, as strings, and ``year`` and ``citations`` as
    nullable integers. A CSV left to pandas' own inference reads an all-digit
    identifier as a number, or as a float once one identifier is missing, and
    a de-duplicating [`scopus_combine`][scopusflow.combine.scopus_combine] then
    matches none of its records against a fresh harvest. The columns
    ``fields="extended"`` adds are read the same way, ``open_access`` as a
    nullable integer and the rest as strings, so an ISSN such as ``"00368075"``
    keeps its leading zeros.

    A file written by another tool reads back as well, provided that it spells
    at least one column as [`to_records`][scopusflow.records.to_records] does
    and, for CSV, that it is encoded as UTF-8 and commas separate its fields. A
    record column that the file lacks is not added, where the R package fills
    it with missing values. An empty CSV field reads as missing, and so does the
    text ``NA``, which the R package writes for a missing value. A field that
    holds the word ``NA`` itself therefore reads as missing too.

    Any other column, such as a screening decision you added, is kept. Parquet
    keeps its type. From a CSV, it takes the type pandas infers, so a code such
    as ``007`` becomes the number 7. A column with a whole number of
    9007199254740992 (``2**53``) or more, such as a long identifier, is read as
    whole numbers when no value is missing and all of them fit in 64 bits.
    Otherwise it stays text, because a float would lose its last digits. The R
    package keeps every such column as text.

    A parquet file comes back with the provenance it was saved with in
    ``attrs``, so its search record reads as the original's did. A parquet
    file written by ``DataFrame.to_parquet`` under pandas 2.1 or later
    returns the ``attrs`` pandas stored. A CSV file carries none.

    Parameters
    ----------
    path:
        The file to read, ending in ``.parquet`` or ``.csv``.

    Returns
    -------
    pandas.DataFrame
        The records, with any provenance in ``attrs``.

    Raises
    ------
    ValueError
        When a CSV file is not encoded as UTF-8, with advice on saving it, or
        when a file has none of the columns of a record set, with the names of
        the columns it has.
    """
    fmt = _format(path)
    if fmt == "parquet":
        _, pq = _pyarrow()
    if not Path(path).exists():
        raise FileNotFoundError(f"File not found: {path}")
    if fmt == "csv":
        frame = _read_csv(path)
        attrs: dict = {}
    else:
        table = pq.read_table(path)
        _check_record_columns(table.column_names, "The file")
        frame = table.to_pandas()
        attrs = _stored_attrs(table.schema.metadata, frame.attrs, path)
        for column in _CHECKPOINT_TEXT:
            if column in frame.columns:
                frame[column] = frame[column].astype("string")
        frame = _as_whole_numbers(frame)
    frame.attrs = attrs
    return frame
