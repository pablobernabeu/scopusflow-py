"""Offline tests for saving a record set and reading it back.

A harvest is a baseline only if it can be kept. ``fetch_plan()`` used to attach
a ``SearchPlan``, a ``datetime`` and a DataFrame as attributes, so
``DataFrame.to_parquet`` raised on every real harvest (pandas 2.1 and later
write ``attrs`` as JSON), and ``merge``, ``groupby(...).apply`` and ``concat``
raised "The truth value of a DataFrame is ambiguous" when pandas compared the
inputs' attributes. A CSV round trip lost every attribute and turned
``scopus_id`` into a number, after which a de-duplicating merge matched nothing.
"""

import json
import sys
import types
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

import scopusflow as sf

#: The records each year cell returns. The 2020 cell holds one record with no
#: Scopus identifier, so a CSV read without a schema infers float64 for the
#: whole column and "85000000003" comes back as 85000000003.0.
_ROWS = {
    "2019": [
        {"eid": "2-s2.0-85000000001", "doi": "10.1/a", "title": "A",
         "creator": "Smith J.", "coverDate": "2019-05-01",
         "publicationName": "Journal", "citedby_count": "3"},
        {"eid": "2-s2.0-85000000002", "doi": "10.1/b", "title": "B",
         "creator": "Doe A.", "coverDate": "2019-07-01",
         "publicationName": "Journal", "citedby_count": "0"},
    ],
    "2020": [
        {"eid": "2-s2.0-85000000003", "doi": "10.1/c", "title": "C",
         "creator": "Roe B.", "coverDate": "2020-02-01",
         "publicationName": "Letters", "citedby_count": None},
        {"eid": None, "doi": "10.1/d", "title": "D", "creator": "Poe C.",
         "coverDate": "2020-03-01", "publicationName": None,
         "citedby_count": "7"},
    ],
}


def _plan():
    return sf.SearchPlan("graphene", years=[2019, 2020], field="TITLE-ABS-KEY",
                         partition="year")


def _harvest(monkeypatch):
    """A real fetch_plan() harvest, from a ScopusSearch double that answers each
    year cell with its own records and reports a total for it."""

    class _Search:
        def __init__(self, query, **kwargs):
            year = query.rsplit(" ", 1)[-1]
            self.results = [dict(row) for row in _ROWS[year]]

        def get_results_size(self):
            return len(self.results)

    scopus = types.ModuleType("pybliometrics.scopus")
    scopus.ScopusSearch = _Search
    pkg = types.ModuleType("pybliometrics")
    pkg.scopus = scopus
    monkeypatch.setitem(sys.modules, "pybliometrics", pkg)
    monkeypatch.setitem(sys.modules, "pybliometrics.scopus", scopus)
    return sf.fetch_plan(_plan())


def _markdown(records) -> str:
    return sf.scopus_search_report(records).format(style="markdown")


def test_a_harvest_survives_merge_groupby_apply_and_concat(monkeypatch):
    records = _harvest(monkeypatch)
    other = _harvest(monkeypatch)

    merged = records.merge(other[["scopus_id", "citations"]], on="scopus_id",
                           how="left", suffixes=("", "_later"))
    assert len(merged) == 4
    firsts = records.groupby("year")[["scopus_id", "doi"]].apply(lambda g: g.head(1))
    assert len(firsts) == 2
    both = pd.concat([records, other], ignore_index=True)
    assert len(both) == 8


def test_the_provenance_a_harvest_carries_is_json_safe(monkeypatch):
    records = _harvest(monkeypatch)
    json.dumps(records.attrs)

    assert records.attrs["plan"] == _plan().to_dict()
    assert sf.SearchPlan.from_dict(records.attrs["plan"]) == _plan()
    assert records.attrs["cell_totals"] == [
        {"cell": 1, "date": "2019", "n_records": 2, "reported_total": 2},
        {"cell": 2, "date": "2020", "n_records": 2, "reported_total": 2},
    ]
    stamp = records.attrs["retrieved_at"]
    assert isinstance(stamp, str)
    assert stamp.endswith("+00:00")
    parsed = datetime.fromisoformat(stamp)
    assert parsed.utcoffset() == timedelta(0)
    assert parsed.microsecond == 0
    assert isinstance(records.attrs["scopusflow_version"], str)


def test_a_plan_round_trips_through_its_dict():
    grid = [
        sf.SearchPlan("a b"),
        sf.SearchPlan("a b", years=range(2015, 2021), field="TITLE-ABS-KEY",
                      partition="year"),
        sf.SearchPlan('a "quoted" query', years=[2019], view="COMPLETE"),
        sf.SearchPlan("a b", years=[2020, 2016], page_size=37, partition="none"),
    ]
    for plan in grid:
        recorded = plan.to_dict()
        assert recorded["schema"] == 1
        assert sorted(recorded) == ["field", "page_size", "partition", "query",
                                    "schema", "view", "years"]
        assert sf.SearchPlan.from_dict(json.loads(json.dumps(recorded))) == plan
    assert sf.SearchPlan("x", years=[2016, 2015]).to_dict()["years"] == [2015, 2016]
    assert sf.SearchPlan("x").to_dict()["years"] is None

    with pytest.raises(ValueError, match="schema 2"):
        sf.SearchPlan.from_dict({**sf.SearchPlan("x").to_dict(), "schema": 2})
    with pytest.raises(ValueError, match="dict"):
        sf.SearchPlan.from_dict("x")


def test_parquet_keeps_the_provenance_and_the_record(monkeypatch, tmp_path):
    pytest.importorskip("pyarrow")
    records = _harvest(monkeypatch)
    path = tmp_path / "baseline.parquet"
    assert sf.write_records(records, path) is records

    restored = sf.read_records(path)
    assert restored.attrs == records.attrs
    assert list(restored.columns) == list(records.columns)
    # Values and missing positions must match. The dtypes may differ under
    # pandas 3, whose inferred "str" dtype marks a missing identifier with NaN
    # where read_records() imposes "string" and pd.NA, so a plain list
    # comparison would ask NaN == NA for a truth value and raise.
    pd.testing.assert_series_equal(restored["scopus_id"], records["scopus_id"],
                                   check_dtype=False)
    assert str(restored["scopus_id"].dtype) == "string"
    assert str(restored["citations"].dtype) == "Int64"
    assert _markdown(restored) == _markdown(records)


def test_parquet_stores_the_provenance_under_its_own_key(monkeypatch, tmp_path):
    pq = pytest.importorskip("pyarrow.parquet")
    records = _harvest(monkeypatch)
    path = tmp_path / "baseline.parquet"
    sf.write_records(records, str(path))

    stored = json.loads(pq.read_schema(path).metadata[b"scopusflow"])
    assert stored == {"schema": 1, "attrs": records.attrs}


def test_attributes_set_by_hand_are_written_in_their_json_form(tmp_path):
    # The guides set a SearchPlan, a datetime and a DataFrame by hand, and the
    # record they render must survive the round trip unchanged.
    pytest.importorskip("pyarrow")
    plan = sf.SearchPlan("graphene supercapacitor", years=range(2015, 2025),
                         field="TITLE-ABS-KEY", partition="year")
    records = sf.example_records()
    records.attrs["plan"] = plan
    records.attrs["retrieved_at"] = datetime(2026, 7, 22, 9, 15, tzinfo=timezone.utc)
    records.attrs["scopusflow_version"] = "0.3.0"
    records.attrs["paging"] = "offset"
    per_year = records.groupby("year").size()
    records.attrs["cell_totals"] = pd.DataFrame({
        "cell": list(range(1, len(per_year) + 1)),
        "date": [str(y) for y in per_year.index],
        "n_records": list(per_year.values),
        "reported_total": list(per_year.values),
    })
    path = tmp_path / "hand.parquet"
    sf.write_records(records, path)

    restored = sf.read_records(path)
    assert restored.attrs["plan"] == plan.to_dict()
    assert restored.attrs["retrieved_at"] == "2026-07-22T09:15:00+00:00"
    assert restored.attrs["cell_totals"][2] == {
        "cell": 3, "date": "2017", "n_records": 10, "reported_total": 10}
    assert _markdown(restored) == _markdown(records)
    # The frame handed in keeps its own objects.
    assert records.attrs["plan"] is plan


def test_csv_keeps_identifiers_as_text_and_counts_as_integers(monkeypatch, tmp_path):
    records = _harvest(monkeypatch)
    path = tmp_path / "baseline.csv"
    sf.write_records(records, path)
    assert b"\r\n" not in path.read_bytes()

    restored = sf.read_records(path)
    assert restored.attrs == {}
    assert list(restored.columns) == list(records.columns)
    assert str(restored["scopus_id"].dtype) == "string"
    assert list(restored["scopus_id"].iloc[:3]) == ["85000000001", "85000000002",
                                                     "85000000003"]
    assert restored["scopus_id"].isna().iloc[3]
    assert str(restored["citations"].dtype) == "Int64"
    assert str(restored["year"].dtype) == "Int64"
    assert list(restored["citations"].fillna(-1)) == [3, 0, -1, 7]

    # The baseline read back still matches its own records in a fresh pull.
    fresh = _harvest(monkeypatch)
    merged = sf.scopus_combine(restored, fresh, dedupe=True)
    assert merged.attrs["combined"]["n_removed"] == 4
    assert len(merged) == 4


def _extended_records():
    """The COMPLETE row of the fixture the R suite shares, under fields="extended",
    and the row both twins expect."""
    from pathlib import Path

    path = Path(__file__).resolve().parent / "fixtures" / "extended-entry.json"
    fixture = json.loads(path.read_text(encoding="utf-8"))
    records = sf.to_records([fixture["pybliometrics"]["complete"]], query=fixture["query"],
                            view="COMPLETE", fields="extended")
    return records, fixture["expected"]["complete"]


@pytest.mark.parametrize("suffix", [".csv", ".parquet"])
def test_an_extended_set_round_trips_with_its_issns_leading_zeros(tmp_path, suffix):
    # CSV carries no types, so an inferred read turned the ISSN 00368075 into
    # the number 368075. The extended text columns are now read as text, and
    # open_access as a whole number, in either format.
    if suffix == ".parquet":
        pytest.importorskip("pyarrow")
    records, expected = _extended_records()
    path = tmp_path / f"extended{suffix}"
    sf.write_records(records, path)
    restored = sf.read_records(path)
    assert list(restored.columns) == list(expected)
    for column, want in expected.items():
        assert restored.loc[0, column] == want, column
    assert str(restored["issn"].dtype) == "string"
    assert str(restored["pubmed_id"].dtype) == "string"
    assert str(restored["open_access"].dtype) == "Int64"


def test_dataframe_to_parquet_accepts_a_harvest(monkeypatch, tmp_path):
    pytest.importorskip("pyarrow")
    records = _harvest(monkeypatch)
    path = tmp_path / "plain.parquet"
    records.to_parquet(path)
    restored = pd.read_parquet(path)
    assert len(restored) == len(records)
    major, minor = (int(part) for part in pd.__version__.split(".")[:2])
    if (major, minor) >= (2, 1):
        assert restored.attrs == records.attrs


def test_the_extension_selects_the_format_and_nothing_else_is_accepted(tmp_path):
    records = sf.example_records()
    with pytest.raises(ValueError, match="'.parquet' or '.csv'"):
        sf.write_records(records, tmp_path / "records.xlsx")
    with pytest.raises(ValueError, match="'.parquet' or '.csv'"):
        sf.read_records(tmp_path / "records.rds")
    with pytest.raises(ValueError, match="record frame"):
        sf.write_records([1, 2], tmp_path / "records.csv")
    with pytest.raises(ValueError, match="single non-empty file path"):
        sf.write_records(records, "  ")
    with pytest.raises(FileNotFoundError):
        sf.read_records(tmp_path / "absent.csv")


def test_parquet_without_pyarrow_says_what_to_install(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "pyarrow", None)
    monkeypatch.setitem(sys.modules, "pyarrow.parquet", None)
    with pytest.raises(ImportError, match=r"scopusflow\[parquet\]"):
        sf.write_records(sf.example_records(), tmp_path / "records.parquet")
    with pytest.raises(ImportError, match=r"scopusflow\[parquet\]"):
        sf.read_records(tmp_path / "records.parquet")


def test_a_provenance_block_from_a_later_schema_is_refused(tmp_path):
    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    table = pa.Table.from_pandas(sf.example_records(), preserve_index=False)
    table = table.replace_schema_metadata({
        **table.schema.metadata,
        b"scopusflow": json.dumps({"schema": 2, "attrs": {}}).encode(),
    })
    path = tmp_path / "later.parquet"
    pq.write_table(table, path)
    with pytest.raises(ValueError, match="schema 2"):
        sf.read_records(path)


def test_a_parquet_written_without_scopusflow_reads_with_no_provenance(tmp_path):
    pytest.importorskip("pyarrow")
    path = tmp_path / "bare.parquet"
    sf.example_records().to_parquet(path)
    restored = sf.read_records(path)
    assert restored.attrs == {}
    assert len(restored) == 138
    assert str(restored["doi"].dtype) == "string"


def test_a_csv_with_blank_fields_reads_as_the_r_twin_reads_it():
    """A CSV this twin writes leaves a missing value blank. The R twin read
    such a field as an empty string, which the rule of scopusflow 0.4.0 took
    for an identifier, so ``dedupe="id_then_doi"`` merged every unidentified
    record into one there while this twin fell back to the DOI. Both twins now
    read the blanks as missing. The file is byte-identical to the R twin's
    tests/testthat/fixtures/blank-fields.csv, whose suite asserts the same."""
    from pathlib import Path

    path = Path(__file__).parent / "fixtures" / "blank-fields.csv"
    records = sf.read_records(path)
    assert len(records) == 5
    assert list(records["scopus_id"].isna()) == [True, True, True, False, True]
    assert list(records["doi"].isna()) == [False, False, False, False, True]
    assert pd.isna(records.loc[4, "publication"])
    assert records.loc[0, "authors"] == "A.I. Mtz-Enríquez"
    # Rows 1 and 2 share a DOI in two spellings and carry no identifier, so
    # every rule keeps one of them, and the twins keep the same rows.
    titles = [t for i, t in enumerate(records["title"]) if i != 1]
    for rule in ("id_or_shared_doi", "id_or_doi", "id_then_doi"):
        assert list(sf.scopus_combine(records, dedupe=rule)["title"]) == titles, rule
    # The authors of row 3 are joined by a bare semicolon, as this twin's 0.3.0
    # joined them, and both twins tally them one by one.
    top = sf.top(records, by="author")
    assert list(top["value"]) == ["A.I. Mtz-Enríquez", "Doe A.", "Lee K.",
                                  "Ono Y.", "Smith J."]
    assert list(top["n"]) == [2, 1, 1, 1, 1]


def test_a_file_without_any_record_column_is_refused_with_the_columns_it_has(tmp_path):
    path = tmp_path / "foreign.csv"
    foreign = pd.DataFrame({"Authors": ["Li X."], "Title": ["Invented"], "Year": [2020],
                            "DOI": ["10.5555/a"]})
    foreign.to_csv(path, index=False)
    message = (r"^The file must have record columns such as scopus_id, doi or title\. "
               r"Found 'Authors', 'Title', 'Year', 'DOI'\.$")
    with pytest.raises(ValueError, match=message):
        sf.read_records(path)
    # A semicolon-separated file, as spreadsheet software saves in many
    # locales, whose rows need not even hold the same number of commas.
    path.write_text("doi;title;year\n" + "10.1/a;A;2020\n10.1/b;A, b;2020\n" * 3, encoding="utf-8")
    with pytest.raises(ValueError, match=(
            r"Found 'doi;title;year'\. Its fields must be separated by commas\.$")):
        sf.read_records(path)
    # Only the first ten names are listed, and an empty file has none.
    path.write_text(",".join(f"c{i}" for i in range(1, 15)) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"'c9', 'c10' and 4 more\.$"):
        sf.read_records(path)
    path.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match=r"Found no columns\.$"):
        sf.read_records(path)


def test_a_parquet_file_without_any_record_column_is_refused_too(tmp_path):
    pytest.importorskip("pyarrow")
    path = tmp_path / "foreign.parquet"
    pd.DataFrame({"DOI": ["10.5555/a"], "Title": ["Invented"]}).to_parquet(path)
    with pytest.raises(ValueError, match=r"Found 'DOI', 'Title'\.$"):
        sf.read_records(path)


def test_a_frame_without_any_record_column_is_not_written(tmp_path):
    # read_records() would refuse the file.
    path = tmp_path / "foreign.csv"
    with pytest.raises(ValueError, match=r"^records must have record columns .* Found 'DOI'\.$"):
        sf.write_records(pd.DataFrame({"DOI": ["10.5555/a"]}), path)
    assert not path.exists()


def test_a_csv_with_some_of_the_record_columns_still_reads(tmp_path):
    path = tmp_path / "some.csv"
    path.write_bytes("\ufeffdoi,Journal\n10.1/a,J\n".encode())
    records = sf.read_records(path)
    assert list(records.columns) == ["doi", "Journal"]
    assert records.loc[0, "doi"] == "10.1/a"
    path.write_text("doi,Journal\n", encoding="utf-8")
    assert sf.read_records(path).shape == (0, 2)


def test_only_an_empty_field_and_na_read_as_missing_as_in_the_r_twin():
    """The R suite asserts the same values on a byte-identical file. pandas'
    own rules read the titles None, null, nan and N/A as missing."""
    from pathlib import Path

    records = sf.read_records(Path(__file__).parent / "fixtures" / "added-columns.csv")

    def values(column):
        return [None if pd.isna(v) else v for v in records[column]]

    assert values("title") == ["None", "null", "nan", "N/A"]
    assert values("doi") == ["10.1000/fixture.a", "10.1000/fixture.b", "10.1000/fixture.c", None]
    assert values("year") == [2020, 2021, None, None]
    assert str(records["year"].dtype) == "Int64"
    assert values("include") == ["yes", "no", None, None]
    assert values("note 1") == ["007", "1.0", "N/A", "NaN, twice"]


def test_a_column_the_user_added_comes_back_from_csv(tmp_path):
    records = sf.example_records().head(3)
    records["include"] = ["yes", "no", None]
    records["note 1"] = ["007", "None", 'a "b",\nc']
    records["score"] = [1.5, None, 3]
    records["rater"] = [2, 1, 2]
    records["kept"] = [True, False, True]
    path = tmp_path / "screened.csv"
    sf.write_records(records, path)
    restored = sf.read_records(path)
    assert list(restored.columns) == list(records.columns)
    assert list(restored["include"])[:2] == ["yes", "no"]
    assert pd.isna(restored.loc[2, "include"])
    assert list(restored["note 1"]) == list(records["note 1"])
    pd.testing.assert_frame_equal(restored[["score", "rater", "kept"]],
                                  records[["score", "rater", "kept"]])
    # A second trip changes nothing.
    sf.write_records(restored, path)
    pd.testing.assert_frame_equal(sf.read_records(path), restored)


def test_a_long_whole_number_in_an_added_column_keeps_every_digit(tmp_path):
    """The R suite asserts the same values on a byte-identical file. A float
    holds every whole number below 2**53 alone, so two long identifiers beside a
    missing one could become equal, and the wrong values were then written
    back."""
    from pathlib import Path

    records = sf.read_records(Path(__file__).parent / "fixtures" / "long-numbers.csv")

    def values(column):
        return [None if pd.isna(v) else v for v in records[column]]

    assert values("screening_key") == ["123456789012345671", None, "123456789012345673"]
    # Past the range of a signed 64-bit integer, pandas read the gap as "".
    assert values("export_key") == ["18446744073709551613", None, "18446744073709551611"]
    # One long whole number is enough, whatever stands beside it.
    assert values("mixed") == ["123456789012345671", "1.5", "2"]
    # pandas leaves a hexadecimal number as text, where R would read it.
    assert values("hex_key") == ["0x1FFFFFFFFFFFFFF1", None, "0x1FFFFFFFFFFFFFF2"]
    # Without a gap, pandas holds the numbers exactly, where R keeps the text.
    assert values("complete_key") == [9007199254740993, 9007199254740994, 9007199254740995]
    assert str(records["complete_key"].dtype) == "int64"
    # A decimal of 17 digits and a whole number below the limit stay numbers.
    assert values("score") == [pytest.approx(0.12345678901234568),
                               pytest.approx(0.30000000000000004), None]
    assert values("sample") == [85000000001, None, 85000000003]
    assert str(records["sample"].dtype) == "float64"
    assert values("short_key") == [1000000000000001, None, 1000000000000002]
    # A second trip changes nothing.
    path = tmp_path / "again.csv"
    sf.write_records(records, path)
    pd.testing.assert_frame_equal(sf.read_records(path), records)


def test_a_whole_number_of_any_length_is_kept(tmp_path):
    # Python refuses to turn a text of more than 4300 digits into an int. pandas
    # gives text for such a column, with "" for the missing value.
    path = tmp_path / "digits.csv"
    path.write_text("doi,key\n10.1/a," + "9" * 5000 + "\n10.1/b,\n", encoding="utf-8")
    key = sf.read_records(path)["key"]
    assert key[0] == "9" * 5000
    assert list(key.isna()) == [False, True]


@pytest.mark.parametrize("space", ["\x1c", "\x85", "\xa0", "\N{EM SPACE}"])
def test_a_number_after_a_space_that_pandas_keeps_reads_as_text(tmp_path, space):
    # float() stops on some of them, U+001C among them.
    path = tmp_path / "spaces.csv"
    path.write_text(f"doi,key\n10.1/a,{space}5\n10.1/b,6\n", encoding="utf-8")
    assert list(sf.read_records(path)["key"]) == [space + "5", "6"]


@pytest.mark.parametrize("text, encoding", [
    ("doi,title\n10.1/a,Müller title\n", "latin-1"),
    ("doi,title,Präferenz\n10.1/a,A,1\n", "latin-1"),
    ("doi,title,note\n10.1/a,A,été\n", "latin-1"),
    ("doi,title,note\n10.1/a,A,‘maybe’\n", "cp1252"),
    ("doi,title\n10.1/a,A\n", "utf-16"),
], ids=["title", "header", "note", "windows", "utf-16"])
def test_a_csv_that_is_not_utf_8_is_refused_with_advice(tmp_path, text, encoding):
    # The error named a byte and its position, and not what to do about it.
    path = tmp_path / "saved.csv"
    path.write_bytes(text.encode(encoding))
    with pytest.raises(ValueError, match=r"^The file must be encoded as UTF-8\. Save it again"):
        sf.read_records(path)
    # The same text saved as UTF-8 reads.
    path.write_bytes(text.encode("utf-8"))
    assert len(sf.read_records(path)) == 1
