"""Offline tests for topic comparison (pure assembly, Wilson band, plot)."""

import sys
import time
import types
from datetime import datetime, timezone

import pandas as pd
import pytest

from scopusflow.compare import _assemble, _comparison_block, compare_topics
from scopusflow.plots import _spread_positions, _wilson


def test_comparison_block_percentages_and_average():
    rows = _comparison_block("q", "comparison", "term", [2018, 2019],
                             {2018: 20, 2019: 40}, {2018: 100, 2019: 100})
    assert [r["comparison_percentage"] for r in rows] == [20.0, 40.0]
    # average rests on period totals: 100 * (60 / 200)
    assert rows[0]["average_comparison_percentage"] == 30.0


def test_the_average_rests_on_the_years_where_both_counts_are_available():
    # A year whose reference total came back missing must not contribute its
    # comparison count to the numerator while contributing nothing to the
    # denominator: that inflates the average past every per-year share in the
    # same frame, and the average also orders the topics in the plot.
    rows = _comparison_block("q", "comparison", "a", [2018, 2019, 2020],
                             {2018: 100, 2019: 500, 2020: 300},
                             {2018: 1000, 2019: None, 2020: 2000})
    assert [r["comparison_percentage"] for r in rows] == [10.0, None, 15.0]
    averages = {r["average_comparison_percentage"] for r in rows}
    assert len(averages) == 1
    assert averages.pop() == pytest.approx(400 / 30)  # 400 over 3000, not 900
    assert rows[1]["reference_n"] is None


def test_comparison_block_missing_reference_yields_none():
    rows = _comparison_block("q", "comparison", "t", [2020], {2020: 5}, {2020: 0})
    assert rows[0]["comparison_percentage"] is None
    assert rows[0]["average_comparison_percentage"] is None


def test_assemble_sorts_reference_first_then_descending_average():
    df = _assemble("ref", "refq", {2020: 100},
                   [("low", "ql", {2020: 5}), ("high", "qh", {2020: 40})], [2020])
    assert df.iloc[0]["query_type"] == "reference"
    comp = df[df["query_type"] == "comparison"]
    assert list(comp["abridged_query"]) == ["high", "low"]


def test_topics_with_equal_shares_come_in_byte_order():
    # The R twin sorts by the same rule in every locale.
    n = {2020: 10}
    df = _assemble("graphene", "q", n, [(t, "q", n) for t in ("carbon", "étain", "Zinc")], [2020])
    assert list(df["abridged_query"]) == ["graphene", "Zinc", "carbon", "étain"]


def test_compare_topics_validates_input():
    with pytest.raises(ValueError):
        compare_topics("", ["x"], [2020])
    with pytest.raises(ValueError):
        compare_topics("ref", [], [2020])
    with pytest.raises(ValueError):
        compare_topics("ref", ["  "], [2020])
    with pytest.raises(ValueError):
        compare_topics("ref", ["x"], [])
    with pytest.raises(ValueError):
        compare_topics("ref", ["x"], None)        # None years -> ValueError, not TypeError
    with pytest.raises(ValueError):
        compare_topics("ref", ["x"], [2020.5])     # non-whole year rejected
    with pytest.raises(ValueError):
        compare_topics("ref", ["x"], [1500])       # out-of-range year rejected


def test_compare_topics_brackets_the_reference_and_each_term(monkeypatch):
    # Joined bare, an AND NOT reference took the term into its negation, so the
    # comparison set was no subset of the reference and shares passed 100%.
    import sys
    import types

    sent = []

    class _ScopusSearch:
        def __init__(self, query, **kwargs):
            sent.append(query)

        def get_results_size(self):
            return 10

    scopus = types.ModuleType("pybliometrics.scopus")
    scopus.ScopusSearch = _ScopusSearch
    pkg = types.ModuleType("pybliometrics")
    pkg.scopus = scopus
    monkeypatch.setitem(sys.modules, "pybliometrics", pkg)
    monkeypatch.setitem(sys.modules, "pybliometrics.scopus", scopus)

    reference = "TITLE-ABS-KEY(hypertension) AND NOT TITLE(rat OR mice)"
    out = compare_topics(reference, ["mindfulness"], [2015])
    assert sent == [
        "(TITLE-ABS-KEY(hypertension) AND NOT TITLE(rat OR mice)) AND PUBYEAR IS 2015",
        "(TITLE-ABS-KEY(hypertension) AND NOT TITLE(rat OR mice)) AND (mindfulness) "
        "AND PUBYEAR IS 2015",
    ]
    comparison = out[out["query_type"] == "comparison"]
    assert list(comparison["query"]) == [
        "(TITLE-ABS-KEY(hypertension) AND NOT TITLE(rat OR mice)) AND (mindfulness)"
    ]

    # With a field, each side is wrapped first and then bracketed, as R does.
    sent.clear()
    compare_topics("graphene OR graphite", ["supercapacitor"], [2015], field="TITLE")
    assert sent == [
        "TITLE(graphene OR graphite) AND PUBYEAR IS 2015",
        "(TITLE(graphene OR graphite)) AND (TITLE(supercapacitor)) AND PUBYEAR IS 2015",
    ]


def _use_search(monkeypatch, search_class):
    scopus = types.ModuleType("pybliometrics.scopus")
    scopus.ScopusSearch = search_class
    pkg = types.ModuleType("pybliometrics")
    pkg.scopus = scopus
    monkeypatch.setitem(sys.modules, "pybliometrics", pkg)
    monkeypatch.setitem(sys.modules, "pybliometrics.scopus", scopus)


def test_a_term_that_repeats_another_once_trimmed_is_counted_once(monkeypatch):
    sent = []

    class _Search:
        def __init__(self, query, **kwargs):
            sent.append(query)

        def get_results_size(self):
            return 10

    _use_search(monkeypatch, _Search)
    out = compare_topics("graphene", ["oxide", "carbon", "oxide ", "oxide"], [2019, 2020])
    assert sent == [f"{query} AND PUBYEAR IS {year}"
                    for query in ("graphene", "(graphene) AND (oxide)", "(graphene) AND (carbon)")
                    for year in (2019, 2020)]
    assert list(out["abridged_query"]) == ["graphene"] * 2 + ["carbon"] * 2 + ["oxide"] * 2

    # Two sets of rows under one label doubled the count beside the topic.
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    from scopusflow.plots import plot_comparison

    ax = plot_comparison(out)
    labels = [text.get_text() for text in ax.texts if "(n =" in text.get_text()]
    assert sorted(labels) == ["carbon (n = 20)", "oxide (n = 20)"]


def test_every_count_is_sent_with_refresh_unless_the_caller_sends_it(monkeypatch):
    # A reference harvested earlier would otherwise be counted from
    # pybliometrics' cache and the terms from the API, a share of mixed
    # provenance that could pass 100%.
    sent = []

    class _Search:
        def __init__(self, query, **kwargs):
            sent.append(kwargs.get("refresh", "not sent"))

        def get_results_size(self):
            return 10

    _use_search(monkeypatch, _Search)
    compare_topics("graphene", ["supercapacitor"], [2019, 2020])
    assert sent == [True] * 4
    sent.clear()
    compare_topics("graphene", ["supercapacitor"], [2019], refresh=False)
    assert sent == [False, False]


def test_a_count_from_pybliometrics_cache_is_warned_about(monkeypatch):
    written = datetime(2026, 7, 1, 9, 30, 15, tzinfo=timezone.utc)
    reference = "graphene AND PUBYEAR IS 2019"

    class _Search:
        # Only the reference was harvested before, so only its count comes
        # from the cache.
        def __init__(self, query, **kwargs):
            self._cached = query == reference

        def get_results_size(self):
            return 2 if self._cached else 3

        def get_cache_file_mdate(self):
            stamp = written.timestamp() if self._cached else time.time()
            return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stamp))

        def get_key_remaining_quota(self):
            return None if self._cached else "19999"

    _use_search(monkeypatch, _Search)
    with pytest.warns(UserWarning, match="pybliometrics' own cache") as caught:
        compare_topics("graphene", ["supercapacitor"], [2019], refresh=False)
    assert len(caught) == 1
    assert f"'{reference}'" in str(caught[0].message)
    assert "2026-07-01 09:30:15 UTC" in str(caught[0].message)


def test_wilson_is_bounded_and_clipped():
    lower, upper = _wilson([20], [100])
    assert 0 <= lower[0] < 20 < upper[0] <= 100
    lo0, _ = _wilson([0], [10])
    assert lo0[0] == 0.0


def _comparison_frame():
    return pd.DataFrame({
        "query": ["q"] * 4, "query_type": ["comparison"] * 4,
        "abridged_query": ["cv", "cv", "dd", "dd"],
        "year": [2019, 2020, 2019, 2020], "n": [20, 30, 5, 8],
        "reference_n": [100, 100, 100, 100],
        "comparison_percentage": [20.0, 30.0, 5.0, 8.0],
        "average_comparison_percentage": [25.0, 25.0, 6.5, 6.5],
    })


def test_plot_comparison_returns_axes():
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    from scopusflow.plots import plot_comparison

    ax = plot_comparison(_comparison_frame())
    assert ax is not None
    assert ax.get_ylabel().startswith("Share")


def test_plot_comparison_highlight_and_validation():
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    from scopusflow.plots import plot_comparison

    plot_comparison(_comparison_frame(), highlight="cv")
    with pytest.raises(ValueError):
        plot_comparison(_comparison_frame(), highlight="nope")
    with pytest.raises(ValueError):
        plot_comparison(pd.DataFrame({"a": [1]}))


def test_spread_positions_separates_close_values_in_order():
    assert _spread_positions([10.0, 10.1, 10.2], 1.0) == [10.0, 11.0, 12.0]
    # already-separated values are untouched
    assert _spread_positions([0.0, 5.0, 10.0], 1.0) == [0.0, 5.0, 10.0]
    # order is preserved regardless of input order
    out = _spread_positions([10.2, 10.0, 10.1], 1.0)
    assert out[1] < out[2] < out[0]


def test_plot_comparison_spreads_converging_end_labels():
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    from scopusflow.plots import plot_comparison

    # Two topics converge to ~20% at the final year; their labels must not stack.
    df = pd.DataFrame({
        "query": ["q"] * 4, "query_type": ["comparison"] * 4,
        "abridged_query": ["a", "a", "b", "b"],
        "year": [2019, 2020, 2019, 2020], "n": [10, 20, 12, 20],
        "reference_n": [100, 100, 100, 100],
        "comparison_percentage": [10.0, 20.0, 12.0, 20.1],
        "average_comparison_percentage": [15.0, 15.0, 16.05, 16.05],
    })
    ax = plot_comparison(df, counts_in_legend=False)
    labels = [t for t in ax.texts if t.get_text() in ("a", "b")]
    assert len(labels) == 2
    # The label text positions (not the line endpoints) are spread apart.
    ys = sorted(t.xyann[1] for t in labels)
    assert ys[1] - ys[0] >= 0.5  # vertically separated despite converging lines


def test_plot_comparison_uses_legend_for_many_topics():
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    from scopusflow.plots import plot_comparison

    rows = []
    for i in range(10):
        for year in (2019, 2020):
            rows.append({
                "query": "q", "query_type": "comparison", "abridged_query": f"t{i}",
                "year": year, "n": 5 + i, "reference_n": 100,
                "comparison_percentage": float(5 + i + (year - 2019)),
                "average_comparison_percentage": float(5 + i),
            })
    ax = plot_comparison(pd.DataFrame(rows))
    assert ax.get_legend() is not None                       # falls back to a legend
    assert not any(t.get_text().startswith("t") for t in ax.texts)  # no direct labels


def test_plot_comparison_labels_directly_for_few_topics():
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    from scopusflow.plots import plot_comparison

    ax = plot_comparison(_comparison_frame(), counts_in_legend=False)  # two topics
    assert ax.get_legend() is None
    assert {t.get_text() for t in ax.texts} >= {"cv", "dd"}


def test_plot_comparison_caption_guards_the_wilson_band():
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    from scopusflow.plots import plot_comparison

    ax = plot_comparison(_comparison_frame())   # has n + reference_n -> a band
    caption = " ".join(t.get_text() for t in ax.texts)
    assert "Source: 'Scopus'" in caption
    # The caption warns the band is not a confidence interval (parity with R).
    assert "not a confidence interval" in caption


def test_plot_comparison_counts_in_legend_default_on():
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    from scopusflow.plots import plot_comparison

    # By default each topic label carries its total record count.
    on = plot_comparison(_comparison_frame())
    assert any("(n =" in t.get_text() for t in on.texts)
    # cv totals 20 + 30 = 50; dd totals 5 + 8 = 13.
    assert any("(n = 50)" in t.get_text() for t in on.texts)
    # The control can be switched off for bare topic labels.
    off = plot_comparison(_comparison_frame(), counts_in_legend=False)
    assert all("(n =" not in t.get_text() for t in off.texts)


def test_plot_comparison_decollides_many_converging_labels():
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from scopusflow.plots import plot_comparison

    # Six topics all converging to ~18-21% at the final year would have stacked,
    # overlapping end-labels without de-collision.
    years = list(range(2015, 2022))
    rows = [{"query": "r", "query_type": "reference", "abridged_query": "ref",
             "year": y, "n": 1000, "reference_n": 1000, "comparison_percentage": 100.0,
             "average_comparison_percentage": 100.0} for y in years]
    for k, end in enumerate([18.0, 18.6, 19.2, 19.8, 20.4, 21.0]):
        for y in years:
            pct = end * (0.5 + 0.5 * (y - years[0]) / (years[-1] - years[0]))
            rows.append({"query": f"t{k}", "query_type": "comparison",
                         "abridged_query": f"topic {k}", "year": y, "n": int(pct * 10),
                         "reference_n": 1000, "comparison_percentage": pct,
                         "average_comparison_percentage": end})
    cmp = pd.DataFrame(rows)

    fig, ax = plt.subplots(figsize=(8, 4.4))
    plot_comparison(cmp, ax=ax)
    plt.tight_layout()
    fig.canvas.draw()  # let the de-collision settle for the final layout
    labels = [t for t in ax.texts if t.get_text().startswith("topic ")]
    assert len(labels) == 6
    # Every label anchor is at least a line of text apart, so the text rows
    # (drawn centred on the anchor) cannot overlap.
    line_px = 8 * fig.dpi / 72
    ys = sorted(ax.transData.transform((0, t.xyann[1]))[1] for t in labels)
    assert all(b - a >= line_px for a, b in zip(ys, ys[1:], strict=False))


def test_years_can_come_from_a_generator(monkeypatch):
    scopus = types.ModuleType("pybliometrics.scopus")
    scopus.ScopusSearch = lambda query, **kwargs: types.SimpleNamespace(
        get_results_size=lambda: 10)
    pkg = types.ModuleType("pybliometrics")
    pkg.scopus = scopus
    monkeypatch.setitem(sys.modules, "pybliometrics", pkg)
    monkeypatch.setitem(sys.modules, "pybliometrics.scopus", scopus)
    given = compare_topics("graphene", ["oxide"], years=(y for y in range(2020, 2022)))
    assert given["year"].tolist() == [2020, 2021] * 2
    with pytest.raises(ValueError, match="years must be a non-empty sequence"):
        compare_topics("graphene", ["oxide"], years=iter(()))
