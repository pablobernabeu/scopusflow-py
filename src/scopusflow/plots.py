"""Minimal matplotlib visualisations for record summaries.

matplotlib is an optional dependency, imported lazily inside each function so the
rest of the package stays usable without it. Each plot accepts a ready-made
summary frame (from :mod:`scopusflow.trend` or :func:`scopusflow.records.top`)
and returns the matplotlib ``Axes`` for further customisation. A figure made here
uses matplotlib's constrained layout, which leaves room for the labels and notes
drawn beside the axes, so a plain ``savefig()`` keeps them whole. An ``Axes``
passed in keeps the layout of its own figure.
"""

from __future__ import annotations

import math
import re
import textwrap

import pandas as pd

#: Viridis-derived brand colours, matching the R package's plots.
_TREND_COLOUR = "#31688E"
_TOP_COLOUR = "#35B779"

#: Intersection-chart colours (concept, intersection, focal), matching the R plot.
_CONCEPT_COLOUR = "#31688E"
_INTERSECTION_COLOUR = "#35B779"
_HIGHLIGHT_COLOUR = "#BB5566"


def _new_axes():
    """The axes of a new figure, whose layout leaves room for what is drawn
    beside them."""
    import matplotlib.pyplot as plt

    return plt.subplots(layout="constrained")[1]


def _clean_axes(ax) -> None:
    """Drop the top and right spines for a lighter, consistent look."""
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)


def _whole_ticks(axis) -> None:
    """Put the ticks of ``axis`` at whole numbers, and otherwise where matplotlib
    puts them by default. Years and record counts have no halves."""
    from matplotlib.ticker import MaxNLocator

    axis.set_major_locator(
        MaxNLocator(nbins="auto", steps=[1, 2, 2.5, 5, 10], integer=True)
    )


def _year_axis(ax) -> None:
    """Mark whole years along x. A single year stands in the middle of an axis
    one year wide, where matplotlib would span a century or more round it."""
    first, last = ax.dataLim.intervalx
    if first == last:
        ax.set_xlim(first - 0.5, last + 0.5)
        ax.set_xticks([first], [f"{first:.0f}"])
    else:
        _whole_ticks(ax.xaxis)
        # matplotlib can write close years as an offset from a rounded one, as
        # it did 2019 and 2020 as -1 and 0 beside '+2.02e3'.
        formatter = ax.xaxis.get_major_formatter()
        if hasattr(formatter, "set_useOffset"):
            formatter.set_useOffset(False)


def plot_trend(trend: pd.DataFrame, ax=None):
    """Plot publication counts over time as a filled area, line and points.

    ``trend`` has columns ``["year", "n"]``, as
    [`scopus_trend`][scopusflow.trend.scopus_trend] and
    [`year_counts`][scopusflow.trend.year_counts] return them. Returns the
    matplotlib ``Axes``. An empty frame raises
    ``ValueError("The trend has no years to plot.")``. ``ax`` is the
    matplotlib ``Axes`` to draw into, and a new figure is made when it is
    ``None``.

    When the years plotted reach the year recorded in
    ``trend.attrs["retrieved_at"]``, a note below the axis label says that the
    year was incomplete when the counts were taken, as in '2026 was incomplete
    when retrieved on 2026-09-29.' Scopus goes on indexing a year's
    publications after the year has begun. The note is read from the recorded
    time alone, never from the clock of the session drawing the figure, so a
    trend that records none is drawn without it.

    A year whose count is missing leaves a gap in the line and in the area, and
    the note names it, as in 'No count for 2017.'
    """
    from .trend import _filtered_note, _incomplete_note, _missing_note

    # An empty frame would otherwise fail inside numpy, or draw an empty axes.
    if len(trend) == 0:
        raise ValueError("The trend has no years to plot.")

    if ax is None:
        ax = _new_axes()

    years = trend["year"]
    counts = trend["n"]
    ax.fill_between(years, counts, alpha=0.16, color=_TREND_COLOUR)
    ax.plot(years, counts, color=_TREND_COLOUR, linewidth=2)
    ax.scatter(years, counts, color=_TREND_COLOUR, s=18, zorder=3)
    ax.set_ylim(bottom=0)
    _year_axis(ax)
    _whole_ticks(ax.yaxis)
    ax.set_xlabel("Year")
    ax.set_ylabel("Records")
    notes = [_missing_note(years, counts), _filtered_note(trend),
             _incomplete_note(years, trend.attrs.get("retrieved_at"))]
    note = "\n".join(line for line in notes if line is not None)
    if note:
        # Left-aligned with the axes and placed beneath the axis label, whose
        # drawn extent sets the height, so the note covers neither the label
        # nor the tick labels at any figure size.
        ax.annotate(
            note, xy=(0, 0), xycoords=("axes fraction", ax.xaxis.label),
            xytext=(0, -4), textcoords="offset points", ha="left", va="top",
            fontsize=7.5, color="#737373", annotation_clip=False,
        )
    _clean_axes(ax)
    return ax


def plot_top(top: pd.DataFrame, ax=None):
    """Plot a horizontal bar chart of the most frequent values, largest on top.

    ``top`` has columns ``["value", "n"]``, as
    [`top`][scopusflow.records.top] returns them. Each bar carries its count
    at its end. ``ax`` is the matplotlib ``Axes`` to draw into, and a new
    figure is made when it is ``None``. Returns the matplotlib ``Axes``. An
    empty tally raises ``ValueError``.
    """
    # An all-missing publication column tallies to no rows at all, which would
    # otherwise surface as an opaque max() error on the label widths below.
    if len(top) == 0:
        raise ValueError("The tally has no rows to plot.")

    if ax is None:
        ax = _new_axes()

    # Reverse so the largest count sits at the top of the chart.
    ordered = top.iloc[::-1]
    # Long names are wrapped, so that they leave room for the bars.
    names = [_wrap(str(value), 45) for value in ordered["value"]]
    bars = ax.barh(names, ordered["n"], color=_TOP_COLOUR)
    labels = [f"{int(n):,}" for n in ordered["n"]]
    ax.bar_label(bars, labels=labels, padding=3, fontsize=8, color="#4d4d4d")
    # Headroom derived from the widest label, so the count on the longest bar
    # stays inside the axes, where a wide one would otherwise clip at the
    # right edge. Mirrors the
    # R plot's label-width-derived axis expansion.
    ax.margins(x=0.04 + 0.024 * max(len(lab) for lab in labels))
    ax.set_xlim(left=0)
    _whole_ticks(ax.xaxis)
    ax.set_xlabel("Records")
    ax.set_ylabel("")
    _clean_axes(ax)
    return ax


def _wilson(x, n, z: float = 1.96):
    """Wilson score interval on a binomial share, as percentages in [0, 100].
    ``x`` is the comparison count and ``n`` the reference count per year."""
    import numpy as np

    x = np.asarray(x, dtype=float)
    n = np.asarray(n, dtype=float)
    phat = x / n
    denom = 1 + z ** 2 / n
    centre = (phat + z ** 2 / (2 * n)) / denom
    margin = (z / denom) * np.sqrt(phat * (1 - phat) / n + z ** 2 / (4 * n ** 2))
    lower = np.clip((centre - margin) * 100, 0, 100)
    upper = np.clip((centre + margin) * 100, 0, 100)
    return lower, upper


def _wrap(text: str, width: int) -> str:
    """Break ``text`` at its spaces into lines of at most ``width`` characters.
    A record count at its end, '(n = 1,204)', stays in one piece, and a word
    longer than a whole line is cut to fit. Text that fits is left as it is."""
    if len(text) <= width:
        return text
    glued = re.sub(r" \(n = ([0-9,]+)\)$", " (n\u00a0=\u00a0\\1)", text)
    lines = textwrap.wrap(glued, width, break_on_hyphens=False)
    return "\n".join(lines).replace("\u00a0", " ")


def _spread_positions(values, gap):
    """Move label positions apart so that no two are closer than ``gap``, in
    their original order, moving each as little as possible (upwards). Used to
    keep direct end-labels legible where lines converge at the right edge.
    ``gap`` is one height for every label, or the height of each, in which case
    two neighbours keep half of each height between them."""
    gaps = [gap] * len(values) if isinstance(gap, (int, float)) else list(gap)
    order = sorted(range(len(values)), key=lambda i: values[i])
    adjusted = list(values)
    for k in range(1, len(order)):
        i, prev = order[k], order[k - 1]
        step = (gaps[i] + gaps[prev]) / 2
        if adjusted[i] < adjusted[prev] + step:
            adjusted[i] = adjusted[prev] + step
    return adjusted


def _decollide_once(ax, anns, xs, y_true, ymax, min_gap, fontsize=8):
    """Spread end-of-line labels vertically so none overlaps another, returning
    whether any label moved.

    The minimum separation is one line of label text converted to data units in
    the current layout, never a fixed fraction of the axis range, so the
    de-collision holds at the figure's actual size. The line height comes from
    the font size and dpi, never from each label's window extent, which keeps
    the gap uniform across labels of different widths. A wrapped label takes
    the height of its lines. It is meant to
    run from a draw (see the handler in :func:`plot_comparison`). Mirrors the R
    plot's vertical label de-collision."""
    try:
        fig = ax.figure
        line_px = fontsize * fig.dpi / 72 * 1.25  # one line of text, with spacing
        inv = ax.transData.inverted()
        line_data = abs(inv.transform((0, line_px))[1] - inv.transform((0, 0))[1])
    except Exception:
        return False
    # What the lines after the first add to each label's height.
    extra = [ann.get_text().count("\n") * line_data for ann in anns]
    gaps = [max(min_gap, line_data) + e for e in extra]
    adjusted = _spread_positions(y_true, gaps)
    overflow = max(y + e / 2 for y, e in zip(adjusted, extra, strict=True)) - ymax
    if overflow > 0:
        adjusted = [y - overflow for y in adjusted]
    moved = False
    for ann, x, y in zip(anns, xs, adjusted, strict=True):
        if abs(ann.xyann[1] - y) > 1e-3:
            ann.xyann = (x, y)
            moved = True
    return moved


def _free_corner(x, y, xlim, ylim):
    """Pick the axes corner with the most free space for an in-panel legend.

    Mirrors the R package's ``sf_free_corner``. The data are normalised to the
    panel's [0, 1] extent, and each corner is scored by its distance to the
    nearest plotted point. The emptiest corner (the largest minimum distance) is
    chosen.
    The return value is the matplotlib ``loc`` string for that corner.
    """
    import numpy as np

    dx = xlim[1] - xlim[0]
    dy = ylim[1] - ylim[0]
    if dx <= 0 or dy <= 0:
        return "upper left"
    xn = (np.asarray(x, dtype=float) - xlim[0]) / dx
    yn = (np.asarray(y, dtype=float) - ylim[0]) / dy
    ok = np.isfinite(xn) & np.isfinite(yn)
    xn, yn = xn[ok], yn[ok]
    if xn.size == 0:
        return "upper left"
    corners = (((0.0, 1.0), "upper left"), ((1.0, 1.0), "upper right"),
               ((0.0, 0.0), "lower left"), ((1.0, 0.0), "lower right"))
    clearance = [float(np.min(np.hypot(xn - cx, yn - cy))) for (cx, cy), _ in corners]
    return corners[int(np.argmax(clearance))][1]


def _legend_layout(ax, labels, fontsize: float = 8) -> tuple[int, list[str]]:
    """The number of columns and the wrapped labels of a legend that fits the
    width of ``ax``. Two columns hold more than eight topics, unless their names
    are too long to stand side by side."""
    from matplotlib.font_manager import FontProperties
    from matplotlib.textpath import text_to_path

    room = ax.get_window_extent().width * 72 / ax.figure.dpi
    font = FontProperties(size=fontsize)
    widths = [text_to_path.get_text_width_height_descent(text, font, False)[0]
              for text in labels]
    # matplotlib's default spacing, in points: each entry has a line of 2 em and
    # a gap of 0.8 em before its text, columns stand 2 em apart, and the legend
    # keeps 0.9 em clear of the axes on either side.
    entry, between, border = 2.8 * fontsize, 2 * fontsize, 1.8 * fontsize
    if len(labels) > 8:
        half = math.ceil(len(labels) / 2)
        if max(widths[:half]) + max(widths[half:]) + 2 * entry + between + border <= room:
            return 2, list(labels)
    per_character = max(w / max(len(text), 1) for w, text in zip(widths, labels, strict=True))
    width = max(int((room - entry - border) / per_character), 10)
    return 1, [_wrap(text, width) for text in labels]


def plot_comparison(comparison: pd.DataFrame, highlight=None, interval: bool = True,
                    counts_in_legend: bool = True, ax=None, legend_inside: bool = False):
    """Plot each comparison topic's share of the reference literature over time.

    ``comparison`` is the frame from
    [`compare_topics`][scopusflow.compare.compare_topics]. With ``interval``,
    a shaded Wilson band shows how stable each yearly share is. The band is
    illustrative and no confidence interval, since Scopus counts are exact.
    ``highlight`` names one topic to draw in an accent colour, the rest in
    grey. With ``counts_in_legend`` (the default), each label carries the
    topic's total record count, for example ``machine learning (n = 1,204)``.

    Without ``highlight``, eight topics or fewer are labelled at the ends of
    their lines, and more than eight are named in a legend instead. With
    ``highlight``, only that topic's line is labelled, and no legend is drawn.
    A label longer than 40 characters is wrapped, and topics whose names take
    too many lines to stand one above the other are named in the legend.
    ``legend_inside`` takes effect only when a legend is drawn. With either
    setting, the legend is drawn inside the axes. With the default ``False``,
    matplotlib picks the position that overlaps the plotted data least
    (``loc="best"``), and with ``True``, the legend goes in whichever corner has
    the most free space. Returns the matplotlib ``Axes``.

    ``ax`` is the matplotlib ``Axes`` to draw into, and a new figure is made
    when it is ``None``.
    """
    import matplotlib.pyplot as plt
    import matplotlib.ticker as mticker

    required = {"query_type", "abridged_query", "year", "comparison_percentage",
                "average_comparison_percentage"}
    if not required.issubset(comparison.columns):
        raise ValueError("comparison must be a topic-comparison frame.")

    comp_all = comparison[comparison["query_type"] == "comparison"]
    # A year whose reference has no records has no share to draw, whatever the
    # topic's own count. Any other share is missing for want of a count. Both are
    # dropped and noted in the caption, mirroring the R plot.
    no_share = comp_all[comp_all["comparison_percentage"].isna()]
    n_no_ref = len(no_share)
    if {"n", "reference_n"}.issubset(no_share.columns):
        counted = no_share[["n", "reference_n"]].apply(pd.to_numeric).astype(float)
        n_no_ref -= int((counted.isna().any(axis=1) & (counted["reference_n"] != 0)).sum())
    n_uncounted = len(no_share) - n_no_ref
    df = comp_all[comp_all["comparison_percentage"].notna()].copy()
    if df.empty:
        raise ValueError("comparison has no comparison topics with a finite share to plot.")

    # The reference topic names the subtitle (it is the 100% denominator).
    ref_rows = comparison[comparison["query_type"] == "reference"]
    ref_names = ref_rows["abridged_query"].dropna().unique() if len(ref_rows) else []
    ref_label = str(ref_names[0]) if len(ref_names) == 1 else None

    order = (df.groupby("abridged_query")["average_comparison_percentage"].first()
             .reset_index()
             .sort_values(["average_comparison_percentage", "abridged_query"],
                          ascending=[False, True]))
    topics = list(order["abridged_query"])
    if highlight is not None and highlight not in topics:
        raise ValueError(f"highlight must be one of: {', '.join(topics)}.")

    # Optionally append each topic's total record count to its label.
    has_counts = counts_in_legend and "n" in df.columns
    totals = df.groupby("abridged_query")["n"].sum() if has_counts else None

    def _label(topic):
        return f"{topic} (n = {int(totals[topic]):,})" if has_counts else topic

    if ax is None:
        ax = _new_axes()
    cmap = plt.get_cmap("viridis")
    spread = max(len(topics) - 1, 1)
    has_band = interval and {"n", "reference_n"}.issubset(df.columns)
    one_year = df["year"].nunique() == 1
    label_points = []

    for i, topic in enumerate(topics):
        sub = df[df["abridged_query"] == topic].sort_values("year")
        is_hi = highlight == topic
        if highlight is not None:
            colour = "#BB5566" if is_hi else "#BFBFBF"
            width = 1.6 if is_hi else 0.8
        else:
            colour = cmap(0.05 + 0.8 * i / spread)
            width = 1.4
        if has_band and (highlight is None or is_hi):
            lo, up = _wilson(sub["n"].to_numpy(), sub["reference_n"].to_numpy())
            if one_year:
                # A filled band over one year has no width, so it is a bar.
                ax.vlines(sub["year"], lo, up, color=colour, alpha=0.16, linewidth=11)
            else:
                ax.fill_between(sub["year"], lo, up, color=colour, alpha=0.16, linewidth=0)
        ax.plot(sub["year"], sub["comparison_percentage"], color=colour,
                linewidth=width, label=_label(topic))
        ax.scatter(sub["year"], sub["comparison_percentage"], color=colour, s=14, zorder=3)
        last = sub.iloc[-1]
        label_points.append((float(last["year"]), float(last["comparison_percentage"]),
                             _wrap(_label(topic), 40), colour, is_hi))

    # Cap the y-axis at the next 5% above the data (and bands), as the R plot
    # does, to remove dead headroom.
    if has_band:
        _, band_upper = _wilson(df["n"].to_numpy(), df["reference_n"].to_numpy())
        top = max(float(df["comparison_percentage"].max()), float(band_upper.max()))
    else:
        top = float(df["comparison_percentage"].max())
    ymax = min(100, math.ceil(top / 5) * 5)
    ax.set_ylim(0, ymax)

    # Label the lines directly when they fit legibly; otherwise fall back to a
    # legend. The gap is the minimum vertical separation between labels, and
    # between the lines of a wrapped one.
    gap = ymax * 0.055
    n_lines = sum(p[2].count("\n") + 1 for p in label_points)
    if highlight is not None:
        to_label = [p for p in label_points if p[4]]
    elif len(topics) <= 8 and (n_lines - 1) * gap <= ymax:
        to_label = label_points
    else:
        to_label = []
        if legend_inside:
            legend_loc = _free_corner(
                df["year"], df["comparison_percentage"],
                (float(df["year"].min()), float(df["year"].max())), (0.0, ymax))
        else:
            legend_loc = "best"
        handles, names = ax.get_legend_handles_labels()
        ncol, names = _legend_layout(ax, names)
        # On a pale ground, as in the R plot, so that the names stay legible where
        # they cover the lines.
        ax.legend(handles, names, fontsize=8, loc=legend_loc, ncol=ncol,
                  frameon=True, framealpha=0.7, edgecolor="none")

    # Place each label just past its line's endpoint. The labels are spread
    # apart at the end (see _decollide_once), once the final layout is known,
    # so none overlaps another.
    anns, label_xs, label_y_true = [], [], []
    if to_label:
        years = df["year"]
        span = float(years.max()) - float(years.min())
        # A single year has no span to scale the gap by, so it takes the width
        # of one year.
        dx = span * 0.015 + 0.1 if span > 0 else 0.02
        for x, y_true, topic, colour, _is_hi in to_label:
            # No leader line: where labels converge they are nudged apart, and a
            # leader to a nudged label then cuts across the neighbouring labels'
            # text. The colour match and shared top-to-bottom order keep each
            # label tied to its line without one.
            anns.append(ax.annotate(
                topic, xy=(x, y_true), xytext=(x + dx, y_true), textcoords="data",
                va="center", ha="left", fontsize=8, linespacing=1, color=colour,
                annotation_clip=False,
            ))
            label_xs.append(x + dx)
            label_y_true.append(y_true)
    ax.set_xlabel("")
    ax.set_ylabel("Share of reference records")
    _year_axis(ax)
    _whole_ticks(ax.yaxis)
    ax.yaxis.set_major_formatter(mticker.PercentFormatter(xmax=100, decimals=0))
    subtitle = "" if ref_label is None else _wrap(
        f"Each line: % of '{ref_label}' records that also match the topic", 75)
    ax.set_title("Topic share within a reference literature, over time",
                 loc="left", fontsize=12, pad=22 + 12.5 * subtitle.count("\n"))
    if subtitle:
        ax.annotate(
            subtitle,
            xy=(0, 1), xycoords="axes fraction", xytext=(0, 6),
            textcoords="offset points", ha="left", va="bottom",
            fontsize=9, color="#555555",
        )
    # A caption that names the source and guards against reading the illustrative
    # Wilson band as an inferential confidence interval (it is not).
    caption = (f"Source: 'Scopus' Search API. Years {int(df['year'].min())} "
               f"to {int(df['year'].max())}.")
    if has_band:
        caption += ("\nShaded band: illustrative Wilson stability range "
                    "(not a confidence interval),\nwider where the reference set is small.")
    for n_left_out, reason in ((n_no_ref, "for want of reference records"),
                               (n_uncounted, "because a count is missing")):
        if n_left_out > 0:
            plural = "" if n_left_out == 1 else "s"
            caption += f"\n{n_left_out} year-topic value{plural} omitted {reason}."
    ax.annotate(caption, xy=(0, 0), xycoords="axes fraction", xytext=(0, -24),
                textcoords="offset points", ha="left", va="top",
                fontsize=7.5, color="#737373")
    _clean_axes(ax)

    if anns:
        # Re-spread the labels on every draw, measuring the rendered text height in
        # the layout that actually applies, so they never overlap however the lines
        # converge or the figure is sized. Running on the draw means it stays
        # correct after the caller tightens the layout. A guard stops the redraw it
        # requests from recursing once the positions have settled.
        _busy = {"on": False}

        def _on_draw(_event=None):
            if _busy["on"]:
                return
            _busy["on"] = True
            try:
                if _decollide_once(ax, anns, label_xs, label_y_true, ymax, gap):
                    ax.figure.canvas.draw_idle()
            finally:
                _busy["on"] = False

        ax.figure.canvas.mpl_connect("draw_event", _on_draw)
        # An initial draw so a one-shot render (savefig without a prior draw) still
        # gets de-collided labels.
        try:
            ax.figure.canvas.draw()
        except Exception:
            pass
    return ax


def plot_scopus_intersections(x, highlight=None, highlight_label=None, ax=None):
    """Plot concept and intersection counts as a horizontal lollipop chart.

    ``x`` is a frame from
    [`scopus_intersections`][scopusflow.intersections.scopus_intersections]
    (columns ``label``, ``n`` and ``type``). Counts run along a logarithmic x
    axis, so concepts whose counts differ by orders of magnitude fit on one
    axis with their smaller intersections. Rows named in ``highlight`` are
    drawn in the focal colour, and ``highlight_label`` names them in the
    legend (derived from their type when unset). Returns the matplotlib
    ``Axes``.

    ``ax`` is the matplotlib ``Axes`` to draw into, and a new figure is made
    when it is ``None``. A row without a positive count cannot be drawn on a
    log axis and is dropped with a warning. ``ValueError`` is raised for a frame
    without rows or without a positive count, for duplicate labels and for a
    ``highlight`` naming a label the frame does not hold.
    """
    import warnings

    from matplotlib.lines import Line2D
    from matplotlib.ticker import FuncFormatter, NullFormatter

    required = {"label", "n", "type"}
    if not required.issubset(x.columns):
        raise ValueError(
            "x must have columns 'label', 'n' and 'type' (see scopus_intersections())."
        )
    df = x.copy()
    if len(df) == 0:
        raise ValueError("The intersections frame has no rows to plot.")
    if df["label"].duplicated().any():
        raise ValueError(
            "The 'label' column must be unique to place each row on its own line."
        )

    if highlight is None:
        highlight = []
    elif isinstance(highlight, str):
        highlight = [highlight]
    else:
        highlight = list(highlight)
    known = set(df["label"])
    if highlight and any(h not in known for h in highlight):
        raise ValueError(
            "highlight must name rows to accent, among: "
            + ", ".join(map(str, df["label"])) + "."
        )

    counts = pd.to_numeric(df["n"], errors="coerce")
    keep = counts.notna() & (counts > 0)
    n_dropped = int((~keep).sum())
    if n_dropped:
        warnings.warn(
            f"{n_dropped} row(s) without a positive count cannot sit on a log axis "
            "and were dropped.",
            stacklevel=2,
        )
    df = df.loc[keep].copy()
    df["n"] = counts[keep].astype(float)
    if len(df) == 0:
        raise ValueError("No row has a positive count to place on the log axis.")

    if highlight_label is None:
        hi_types = set(df.loc[df["label"].isin(highlight), "type"])
        highlight_label = {
            frozenset({"intersection"}): "Focal intersection",
            frozenset({"concept"}): "Focal concept",
        }.get(frozenset(hi_types), "Focal set")

    df["grp"] = [
        "highlight" if lab in highlight else typ
        for lab, typ in zip(df["label"], df["type"], strict=True)
    ]
    df = df.sort_values("n", kind="stable").reset_index(drop=True)

    colours = {
        "concept": _CONCEPT_COLOUR,
        "intersection": _INTERSECTION_COLOUR,
        "highlight": _HIGHLIGHT_COLOUR,
    }
    legend_names = {
        "concept": "Concept",
        "intersection": "Intersection",
        "highlight": highlight_label,
    }

    lo = max(1.0, df["n"].min()) * 0.55  # the smallest point clears the axis
    hi = df["n"].max() * 4               # headroom for the widest count label
    # A constant ratio (not increment) beyond each point renders as a constant
    # pixel gap on a log axis, mirroring the R plot's label placement.
    gap_mult = 10 ** (0.024 * math.log10(hi / lo))

    if ax is None:
        ax = _new_axes()

    for y, (_, row) in enumerate(df.iterrows()):
        colour = colours[row["grp"]]
        ax.hlines(y, lo, row["n"], color=colour, linewidth=1.6, zorder=1)
        ax.scatter(row["n"], y, color=colour, s=42, zorder=2)
        ax.text(row["n"] * gap_mult, y, f"{int(row['n']):,}",
                va="center", ha="left", fontsize=8, color="#4d4d4d")

    ax.set_yticks(range(len(df)))
    names = [_wrap(str(label), 45) for label in df["label"]]
    ax.set_yticklabels(names)
    ax.set_xscale("log")
    ax.set_xlim(lo, hi)
    ax.xaxis.set_major_formatter(
        FuncFormatter(lambda v, _pos: f"{int(v):,}" if v >= 1 else f"{v:g}")
    )
    ax.xaxis.set_minor_formatter(NullFormatter())
    ax.set_xlabel("Records (log scale)")
    # Broken where long row names leave the axes narrower than the title. A line
    # that matplotlib wraps itself gets no room in its earlier versions.
    long = max(len(line) for name in names for line in name.split("\n")) > 25
    ax.set_title("Records matching each concept" + ("\n" if long else " ")
                 + "and intersection", wrap=True)
    _clean_axes(ax)

    present = [g for g in ("concept", "intersection", "highlight")
               if (df["grp"] == g).any()]
    handles = [
        Line2D([0], [0], marker="o", linestyle="", markersize=7,
               color=colours[g], label=legend_names[g])
        for g in present
    ]
    if handles:
        # The lowest row has the smallest count, which leaves this corner free.
        ax.legend(handles=handles, loc="lower right", frameon=False, fontsize=8)
    return ax
