"""Offline tests for the matplotlib plotting layer (skipped if matplotlib absent)."""

import pytest

matplotlib = pytest.importorskip("matplotlib")
matplotlib.use("Agg")

import pandas as pd  # noqa: E402

from scopusflow.plots import plot_comparison, plot_top, plot_trend  # noqa: E402


def test_plot_trend_returns_an_axes():
    trend = pd.DataFrame({"year": [2018, 2019, 2020], "n": [3, 5, 4]})
    ax = plot_trend(trend)
    assert isinstance(ax, matplotlib.axes.Axes)


def test_plot_trend_rejects_an_empty_trend_by_name():
    # An empty frame used to fail inside numpy with "ufunc 'isfinite' not
    # supported". The message is the R twin's.
    with pytest.raises(ValueError, match="^The trend has no years to plot.$"):
        plot_trend(pd.DataFrame({"year": [], "n": []}))


def test_plot_trend_draws_a_year_without_records_at_zero():
    from scopusflow.trend import year_counts

    ax = plot_trend(year_counts(pd.DataFrame({"year": [2017, 2017, 2019]})))
    x, y = ax.lines[0].get_data()
    assert list(x) == [2017, 2018, 2019]
    assert list(y) == [2, 0, 1]


def _notes(ax):
    return [t.get_text() for t in ax.texts if "incomplete" in t.get_text()]


def test_plot_trend_says_when_its_last_year_was_still_being_indexed():
    trend = pd.DataFrame({"year": [2024, 2025, 2026], "n": [30, 40, 12]})
    # The note is read from the recorded retrieval time, never from the
    # session's clock, so a trend that records none carries no note.
    assert _notes(plot_trend(trend)) == []
    trend.attrs["retrieved_at"] = "2026-09-29T10:15:00+00:00"
    ax = plot_trend(trend)
    assert _notes(ax) == ["2026 was incomplete when retrieved on 2026-09-29."]
    # It sits below the axis label, where it covers neither the label nor the
    # tick labels.
    ax.figure.canvas.draw()
    note = next(t for t in ax.texts if "incomplete" in t.get_text())
    assert note.get_window_extent().y1 <= ax.xaxis.label.get_window_extent().y0
    # A span that ends before the year of retrieval carries no note.
    trend.attrs["retrieved_at"] = "2027-02-01T10:15:00+00:00"
    assert _notes(plot_trend(trend)) == []


def test_plot_top_returns_an_axes_with_expected_bars():
    top = pd.DataFrame({"value": ["Nature", "Cell", "Science"], "n": [9, 5, 2]})
    ax = plot_top(top)
    assert isinstance(ax, matplotlib.axes.Axes)
    assert len(ax.patches) == 3


def test_plot_top_count_labels_fit_inside_the_axes():
    top = pd.DataFrame({"value": ["Nature", "Cell"], "n": [12345, 5]})
    ax = plot_top(top)
    labels = [t for t in ax.texts if t.get_text() == "12,345"]
    assert labels, "the widest bar should carry a formatted count label"
    ax.figure.canvas.draw()
    assert labels[0].get_window_extent().x1 <= ax.get_window_extent().x1


def test_plot_top_rejects_an_empty_tally_by_name():
    # top() returns no rows for a record set whose publication column is all
    # missing; that used to surface as an opaque max() error on label widths.
    empty = pd.DataFrame({"value": [], "n": []})
    with pytest.raises(ValueError, match="no rows to plot"):
        plot_top(empty)


def _comparison_frame(n_topics):
    """A minimal comparison frame with enough topics to force a legend."""
    years = [2018, 2019, 2020]
    rows = [
        {"query": "ref", "query_type": "reference", "abridged_query": "reference",
         "year": year, "n": 100, "reference_n": 100,
         "comparison_percentage": 100.0, "average_comparison_percentage": 100.0}
        for year in years
    ]
    for t in range(n_topics):
        for year in years:
            rows.append({
                "query": f"topic {t}", "query_type": "comparison",
                "abridged_query": f"topic {t}", "year": year, "n": 10 + t,
                "reference_n": 100, "comparison_percentage": float(10 + t),
                "average_comparison_percentage": float(10 + t),
            })
    return pd.DataFrame(rows)


def test_plot_comparison_accepts_legend_inside():
    # Many topics so a legend is drawn rather than direct line labels.
    cmp = _comparison_frame(n_topics=10)
    ax = plot_comparison(cmp, legend_inside=True)
    assert isinstance(ax, matplotlib.axes.Axes)
    assert ax.get_legend() is not None


def _on_the_page(ax, dpi=100):
    """Whether everything written on a figure saved at ``dpi`` lies within it."""
    from io import BytesIO

    fig = ax.figure
    fig.set_dpi(dpi)
    fig.savefig(BytesIO(), dpi=dpi)
    page = fig.canvas.get_width_height()
    texts = [*ax.texts, ax.title, ax._left_title, ax.xaxis.label, ax.yaxis.label]
    # A tick beyond the view has a label too, which is never drawn.
    for axis in (ax.xaxis, ax.yaxis):
        low, high = sorted(axis.get_view_interval())
        texts += [label for at, label in
                  zip(axis.get_ticklocs(), axis.get_ticklabels(), strict=True)
                  if low <= at <= high]
    boxes = [t.get_window_extent() for t in texts if t.get_text()]
    return all(b.x0 >= -1 and b.y0 >= -1 and b.x1 <= page[0] + 1 and b.y1 <= page[1] + 1
               for b in boxes)


def test_a_saved_figure_keeps_its_labels_and_notes():
    from scopusflow.plots import plot_scopus_intersections

    cmp = _comparison_frame(n_topics=4)
    cmp["abridged_query"] = cmp["abridged_query"].replace(
        {"topic 0": "natural language processing", "topic 1": "medical imaging"})
    # The letters of small text are a little narrower at some resolutions.
    for dpi in (72, 100, 300):
        assert _on_the_page(plot_comparison(cmp), dpi)
        assert _on_the_page(
            plot_comparison(cmp, highlight="natural language processing"), dpi)

    trend = pd.DataFrame({"year": [2024, 2025, 2026], "n": [30, 40, 12]})
    trend.attrs["retrieved_at"] = "2026-09-29T10:15:00+00:00"
    assert _on_the_page(plot_trend(trend))

    names = ["International Journal of Hydrogen Energy", "Carbon"]
    assert _on_the_page(plot_top(pd.DataFrame({"value": names, "n": [9, 5]})))
    sets = pd.DataFrame({
        "label": ["semantic priming", "semantic priming × mental simulation"],
        "n": [6600, 18], "type": ["concept", "intersection"]})
    ax = plot_scopus_intersections(sets)
    assert _on_the_page(ax)
    # The legend stands clear of both rows.
    legend = ax.get_legend().get_window_extent()
    for y, n in enumerate((18, 6600)):
        x, y = ax.transData.transform((n, y))
        assert not (legend.x0 < x + 40 and legend.y0 < y < legend.y1)


def test_axes_passed_in_keep_the_layout_of_their_figure():
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots()
    before = ax.get_position().bounds
    plot_trend(pd.DataFrame({"year": [2018, 2019], "n": [3, 5]}), ax=ax)
    fig.canvas.draw()
    assert ax.get_position().bounds == before


@pytest.fixture(autouse=True)
def _close_figures():
    """matplotlib keeps every figure open, and warns beyond twenty."""
    yield
    matplotlib.pyplot.close("all")


def _ticks(axis):
    """The ticks drawn within the view of an axis, as (position, label)."""
    axis.figure.canvas.draw()
    low, high = sorted(axis.get_view_interval())
    return [(at, label.get_text())
            for at, label in zip(axis.get_ticklocs(), axis.get_ticklabels(), strict=True)
            if low <= at <= high]


@pytest.mark.parametrize("n_years", [1, 2, 3, 4, 10, 12, 20, 25])
def test_the_year_axis_marks_whole_years(n_years):
    years = list(range(2000, 2000 + n_years))
    cmp = pd.concat([_comparison_frame(n_topics=2).query("year == 2018").assign(year=y)
                     for y in years])
    for ax in (plot_trend(pd.DataFrame({"year": years, "n": [30] * n_years})),
               plot_comparison(cmp)):
        ticks = _ticks(ax.xaxis)
        assert ticks
        assert all(at == round(at) and label == f"{at:.0f}" for at, label in ticks)
        if n_years <= 4:
            assert [int(at) for at, _ in ticks] == years


def test_a_single_year_stands_in_an_axis_one_year_wide():
    ax = plot_trend(pd.DataFrame({"year": [2020], "n": [10]}))
    assert ax.get_xlim() == (2019.5, 2020.5)
    ax = plot_comparison(_comparison_frame(n_topics=2).query("year == 2018"))
    assert ax.get_xlim() == (2017.5, 2018.5)
    # The label starts clear of the point, and the band is a bar, since a filled
    # band over one year has no width.
    assert all(0.015 < t.xyann[0] - t.xy[0] < 0.05 for t in ax.texts if "(n =" in t.get_text())
    bars = [c for c in ax.collections if isinstance(c, matplotlib.collections.LineCollection)]
    assert len(bars) == 2
    # A second trend on the same axes does not narrow them to its own year.
    ax = plot_trend(pd.DataFrame({"year": [2010, 2020], "n": [10, 12]}))
    plot_trend(pd.DataFrame({"year": [2015], "n": [10]}), ax=ax)
    assert ax.get_xlim()[0] <= 2010 and ax.get_xlim()[1] >= 2020


@pytest.mark.parametrize("largest", [1, 2, 3, 5, 10, 19, 400])
def test_the_count_axes_mark_whole_records(largest):
    trend = plot_trend(pd.DataFrame({"year": [2018, 2019], "n": [largest, 1]}))
    top = plot_top(pd.DataFrame({"value": ["Carbon", "Nature"], "n": [largest, 1]}))
    for axis in (trend.yaxis, top.xaxis):
        ticks = _ticks(axis)
        assert len(ticks) >= 2
        assert all(at == round(at) for at, _ in ticks)


def test_the_share_axis_labels_each_tick_with_its_own_value():
    # Up to 20%, ticks at 2.5, 7.5, 12.5 and 17.5 would be labelled 2%, 8%, 12%
    # and 18%.
    ax = plot_comparison(_comparison_frame(n_topics=4))
    assert ax.get_ylim()[1] == 25
    cmp = _comparison_frame(n_topics=4)
    cmp["reference_n"] *= 10
    cmp["n"] *= 10
    ax = plot_comparison(cmp)
    assert ax.get_ylim()[1] == 20
    assert all(label == f"{at:g}%" for at, label in _ticks(ax.yaxis))


def test_wrap_breaks_at_spaces_and_keeps_the_count_in_one_piece():
    from scopusflow.plots import _wrap

    long = '"virtual reality" OR "augmented reality" (n = 1,462)'
    assert _wrap(long, 80) == long
    assert _wrap(long, 42) == '"virtual reality" OR "augmented reality"\n(n = 1,462)'
    # A word wider than a whole line is cut to fit, and a hyphen is no break.
    assert _wrap("abcdefghijk l (n = 5)", 9) == "abcdefghi\njk l\n(n = 5)"
    assert _wrap("solid-state cell", 8) == "solid-st\nate cell"


def _named(names):
    """A comparison frame whose topics carry the given names."""
    cmp = _comparison_frame(n_topics=len(names))
    return cmp.replace({"abridged_query": {f"topic {i}": n for i, n in enumerate(names)}})


def test_long_topic_names_are_wrapped_rather_than_cut(recwarn):
    long = ('"virtual reality" OR "augmented reality" OR "mixed reality" OR '
            '"extended reality" OR "immersive environment"')
    for highlight in (None, long):
        ax = plot_comparison(_named(["gamification", long]), highlight=highlight)
        assert _on_the_page(ax)
        label = next(t for t in ax.texts if "immersive" in t.get_text())
        assert label.get_text().replace("\n", " ") == f"{long} (n = 33)"
    # Wrapped labels keep a whole label's height between them.
    ax = plot_comparison(_named([f"topic {i} in energy storage and conversion devices"
                                 for i in range(5)]))
    ax.figure.canvas.draw()
    boxes = sorted((t.get_window_extent() for t in ax.texts if "energy" in t.get_text()),
                   key=lambda b: b.y0)
    assert len(boxes) == 5
    assert all(below.y1 <= above.y0 for below, above in zip(boxes, boxes[1:], strict=False))
    # So is a long reference, and the names of the rows of a bar chart.
    cmp = _comparison_frame(n_topics=2).replace({"abridged_query": {"reference": long}})
    assert _on_the_page(plot_comparison(cmp))
    assert _on_the_page(plot_top(pd.DataFrame({"value": [long, "Carbon"], "n": [2, 1]})))
    assert not [w for w in recwarn if "constrained_layout" in str(w.message)]


def _columns(legend):
    # Named _ncol before matplotlib 3.6.
    return legend._ncols if hasattr(legend, "_ncols") else legend._ncol


def test_a_legend_of_many_topics_fits_the_axes():
    def legend_of(names, **kwargs):
        ax = plot_comparison(_named(names), **kwargs)
        ax.figure.canvas.draw()
        legend, inside = ax.get_legend().get_window_extent(), ax.get_window_extent()
        assert legend.x0 >= inside.x0 - 1 and legend.x1 <= inside.x1 + 1
        return ax.get_legend()

    short = [f"further topic {i}" for i in range(10)]
    long = [f"{name} in energy storage and conversion" for name in short]
    longer = [f"{name} and in the recovery of heat from industry" for name in long]
    assert _columns(legend_of(short)) == 2
    for legend_inside in (False, True):
        assert _columns(legend_of(long, legend_inside=legend_inside)) == 1
        wrapped = legend_of(longer, legend_inside=legend_inside)
        assert all("\n" in t.get_text() for t in wrapped.get_texts())
    # Eight names that take three lines each cannot stand one above the other.
    assert len(legend_of([f"{name} and of steam" for name in longer[:8]]).get_texts()) == 8


def test_a_year_without_a_count_is_a_gap_that_the_note_names():
    trend = pd.DataFrame({"year": range(2015, 2021), "n": [10, 12, None, 30, 20, 15]})
    ax = plot_trend(trend)
    assert [t.get_text() for t in ax.texts] == ["No count for 2017."]
    # One area on each side of the gap.
    assert len(ax.collections[0].get_paths()) == 2
    trend.attrs["retrieved_at"] = "2020-09-29T10:15:00+00:00"
    assert [t.get_text() for t in plot_trend(trend).texts] == [
        "No count for 2017.\n2020 was incomplete when retrieved on 2020-09-29."]


def test_missing_note_lists_the_years_or_counts_them():
    from scopusflow.trend import _missing_note

    assert _missing_note([2015, 2016], [0, 3]) is None
    assert _missing_note([2015, 2016, 2017], [None, 3, float("nan")]) == "No count for 2015, 2017."
    assert _missing_note(range(2001, 2013), [pd.NA] * 12) == "No count for 12 of the years."


def test_the_caption_tells_a_missing_count_from_an_empty_reference_set():
    from scopusflow.compare import _assemble

    def omitted(ref, topics):
        years = list(range(2016, 2016 + len(ref)))
        cmp = _assemble("ref", "q", dict(zip(years, ref, strict=True)),
                        [(name, "q", dict(zip(years, n, strict=True)))
                         for name, n in topics.items()], years)
        caption = next(t.get_text() for t in plot_comparison(cmp).texts
                       if t.get_text().startswith("Source"))
        return caption.split("\n")[3:]

    # The topic's own count is missing, and the reference has 200 records.
    assert omitted([200] * 3, {"alpha": [20, 22, 25], "beta": [40, 45, None]}) == [
        "1 year-topic value omitted because a count is missing."]
    # The reference has no records in 2017 and no count in 2020.
    assert omitted([200, 0, 200, 200, None],
                   {"alpha": [20, 0, 25, 30, 31], "beta": [40, None, 50, None, 50]}) == [
        "2 year-topic values omitted for want of reference records.",
        "3 year-topic values omitted because a count is missing."]
    assert omitted([5, 5], {"a": [1, 2]}) == []


def test_two_close_years_are_written_in_full():
    # matplotlib wrote 2019 and 2020 as -1 and 0 beside '+2.02e3'.
    for years in ([2019, 2020], [1999, 2000]):
        ax = plot_trend(pd.DataFrame({"year": years, "n": [5, 7]}))
        labels = [label for at, label in _ticks(ax.xaxis) if at in years]
        assert labels == [str(y) for y in years]
        assert ax.xaxis.get_offset_text().get_text() == ""
