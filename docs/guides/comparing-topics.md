# Comparing topics

A bibliometric study often asks how the internal emphasis of a literature shifts over time. Within deep-learning research, for example, it might ask whether the share of work that also concerns medical imaging is growing faster than the share about computer vision. [`compare_topics`][scopusflow.compare.compare_topics] answers that question by counting, and [`plot_comparison`][scopusflow.plots.plot_comparison] shows the answer. The comparison contacts the Scopus API, so it is shown but not run. The plotting is reproduced offline from a frame of the same shape.

```python exec="1" session="comparing-topics"
import html as _html
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from io import StringIO


def _clean_table(html_table):
    # Drop pandas' own class and header alignment so the theme's table
    # styling (padding, borders, the navy header band) applies instead.
    return (html_table.replace(' class="dataframe"', "")
                      .replace(' style="text-align: right;"', ""))


def out(x):
    if isinstance(x, pd.DataFrame):
        print(_clean_table(x.to_html(index=False, border=0)))
    elif isinstance(x, pd.Series):
        label = x.index.name or "value"
        df = x.rename("count").reset_index()
        df.columns = [label, "count"]
        print(_clean_table(df.to_html(index=False, border=0)))
    else:
        print("<pre><code>" + _html.escape(str(x)) + "</code></pre>")


def show():
    plt.gcf().set_size_inches(8, 4.2)
    # Fit the layout to the size, and let the label de-collision settle, before saving.
    plt.gcf().canvas.draw()
    buffer = StringIO()
    # Transparent so the page background shows through in both colour schemes;
    # matplotlib otherwise paints an opaque white figure and axes patch.
    plt.savefig(buffer, format="svg", transparent=True)
    plt.close()
    print(buffer.getvalue())
```

## What the comparison measures

For each year and each comparison term, the function counts the records matching both the reference topic and that term, and expresses the count as a percentage of the records matching the reference alone. A value of 30% for 'computer vision' in 2020 means that 30% of the deep-learning records that year also mention computer vision. The reference is the denominator, so it sits at 100% by construction and is not drawn.

Running [`compare_topics`][scopusflow.compare.compare_topics] makes one count request per term per year, plus one per year for the reference topic, so it needs a Scopus key configured through pybliometrics and counts against your quota. Keep the number of terms and years modest.

```python
import pybliometrics

import scopusflow as sf

pybliometrics.init()   # once per session, before the first search

cmp = sf.compare_topics(
    reference_query="deep learning",
    comparison_terms=[
        "computer vision",
        "natural language processing",
        "medical imaging",
        "drug discovery",
    ],
    years=range(2013, 2022),
    field="TITLE-ABS-KEY",
)
```

The `field` argument wraps every term in the same field tag, the way [`scopus_query`][scopusflow.query.scopus_query] does, so each side of the AND searches the title, abstract and keywords.

## The shape of the result

The result is a tidy pandas frame with one row per topic and year, carrying the stable [`COMPARISON_COLUMNS`][scopusflow.compare.COMPARISON_COLUMNS] schema. We build one here with the same columns, and the rest of the guide runs without a key. Its reference set grows over the period, which the uncertainty band reflects.

```python exec="1" source="block" session="comparing-topics"
import numpy as np
import pandas as pd
import scopusflow as sf

years = list(range(2013, 2022))
ref_n = np.linspace(400, 1600, len(years)).round().astype(int)
counts = {
    "computer vision": np.linspace(140, 720, len(years)).round().astype(int),
    "natural language processing":
        np.linspace(90, 540, len(years)).round().astype(int),
    "medical imaging": np.linspace(15, 260, len(years)).round().astype(int),
    "drug discovery": np.linspace(8, 170, len(years)).round().astype(int),
}

rows = []
for year, n in zip(years, ref_n):
    rows.append({
        "query": "TITLE-ABS-KEY(deep learning)", "query_type": "reference",
        "abridged_query": "deep learning", "year": year, "n": int(n),
        "reference_n": int(n), "comparison_percentage": 100.0,
        "average_comparison_percentage": 100.0,
    })
for topic, series in counts.items():
    avg = 100.0 * series.sum() / ref_n.sum()
    for year, n, ref in zip(years, series, ref_n):
        rows.append({
            "query": f"(TITLE-ABS-KEY(deep learning)) AND (TITLE-ABS-KEY({topic}))",
            "query_type": "comparison",
            "abridged_query": topic, "year": year, "n": int(n),
            "reference_n": int(ref),
            "comparison_percentage": 100.0 * n / ref,
            "average_comparison_percentage": avg,
        })

cmp = pd.DataFrame(rows, columns=sf.compare.COMPARISON_COLUMNS)
out(cmp.head())
```

The `comparison_percentage` column is the per-year share, and `average_comparison_percentage` is the same ratio computed over the whole period, which orders the topics in the plot. A year in which the reference has no records has no defined share, so [`compare_topics`][scopusflow.compare.compare_topics] records it as a missing value. A zero there would be read as a real observation.

## A first plot

With the optional `plot` extra installed, [`plot_comparison`][scopusflow.plots.plot_comparison] draws each comparison topic as a line and returns the matplotlib `Axes`.

```python exec="1" source="block" html="1" session="comparing-topics"
ax = sf.plot_comparison(cmp)
show()
```

The chart uses a colour-blind-safe palette. Because there are only a few topics, it labels each line at its end, so the reader never has to match colours to a legend. Each label carries the topic's total record count.

The shaded band around each line is a Wilson stability range. It is wide in the early years, when the reference set is small and the share would move easily, and narrows as the literature grows. Scopus returns exact counts, so nothing here is a sample from which an interval could be estimated. The band is illustrative, as the caption on the figure states.

## When lines converge at the right end

Direct labels are legible only if they do not overlap, and topics sometimes end the period at nearly the same share. [`plot_comparison`][scopusflow.plots.plot_comparison] spreads converging labels apart automatically when the figure is drawn, so they stay readable in any figure tall enough to stack them. Here, six sub-areas of materials-science research all end 2013–2021 within three points of one another.

```python exec="1" source="block" html="1" session="comparing-topics"
years = list(range(2013, 2022))
ends = {"graphene": 18, "perovskites": 18.6, "MXenes": 19.2,
        "COFs": 19.8, "MOFs": 20.4, "aerogels": 21}
ref_n = np.linspace(500, 2000, len(years)).round().astype(int)

rows = []
for year, n in zip(years, ref_n):
    rows.append({
        "query": "q", "query_type": "reference",
        "abridged_query": "energy materials", "year": year, "n": int(n),
        "reference_n": int(n), "comparison_percentage": 100.0,
        "average_comparison_percentage": 100.0,
    })
for topic, end in ends.items():
    for i, (year, n) in enumerate(zip(years, ref_n)):
        pct = end * (0.5 + 0.5 * i / (len(years) - 1))
        rows.append({
            "query": topic, "query_type": "comparison",
            "abridged_query": topic, "year": year, "n": int(pct * n / 100),
            "reference_n": int(n), "comparison_percentage": pct,
            "average_comparison_percentage": end,
        })

cmp_converging = pd.DataFrame(rows, columns=sf.compare.COMPARISON_COLUMNS)
ax = sf.plot_comparison(cmp_converging)
show()
```

Each of the six labels stays readable, colour-matched to its own line and spread in the same order as the line ends.

## Drawing the eye to one topic

When one topic is the focus of a figure, `highlight` draws it in an accent colour and the other topics in grey. Only the highlighted topic keeps its band. The named topic must be one of the comparison topics in the frame.

```python exec="1" source="block" html="1" session="comparing-topics"
ax = sf.plot_comparison(cmp, highlight="medical imaging")
show()
```

## Adjusting the labels and the band

The count suffix on each label can be turned off with `counts_in_legend`, and the band can be removed with `interval`.

```python exec="1" source="block" html="1" session="comparing-topics"
ax = sf.plot_comparison(cmp, counts_in_legend=False, interval=False)
show()
```

The return value is an ordinary matplotlib `Axes`, so a different style, a saved file or any further adjustment takes one method call, for instance `ax.figure.savefig("topics.png", dpi=200)`.

## Placing the legend

Beyond a handful of topics, the direct labels would collide, so [`plot_comparison`][scopusflow.plots.plot_comparison] draws a legend. By default, matplotlib chooses where inside the axes the legend sits. With `legend_inside=True`, the legend is placed in whichever corner of the axes has the most free space.

```python exec="1" source="block" html="1" session="comparing-topics"
many = ["lithium-ion", "sodium-ion", "solid-state electrolytes",
        "silicon anodes", "lithium-sulfur", "redox flow",
        "supercapacitors", "thermoelectrics", "photocatalysis",
        "fuel cells"]
ref_n = np.linspace(500, 2000, len(years)).round().astype(int)

rows = []
for year, n in zip(years, ref_n):
    rows.append({
        "query": "q", "query_type": "reference",
        "abridged_query": "energy materials", "year": year, "n": int(n),
        "reference_n": int(n), "comparison_percentage": 100.0,
        "average_comparison_percentage": 100.0,
    })
for i, topic in enumerate(many):
    end = 6 + i
    for j, (year, n) in enumerate(zip(years, ref_n)):
        pct = end * (0.5 + 0.5 * j / (len(years) - 1))
        rows.append({
            "query": topic, "query_type": "comparison",
            "abridged_query": topic, "year": year,
            "n": int(pct * n / 100), "reference_n": int(n),
            "comparison_percentage": pct, "average_comparison_percentage": end,
        })

cmp_many = pd.DataFrame(rows, columns=sf.compare.COMPARISON_COLUMNS)
ax = sf.plot_comparison(cmp_many, legend_inside=True)
show()
```

The legend has taken the top-left corner, which the rising lines leave free, and has split into two columns because there are more than eight topics. The corner has to accommodate names of this length, and short placeholder names would make the fit look better than it is. The fit is therefore worth checking against real topic names. Names too long to stand side by side are listed in one column, and a name wider than the axes is wrapped.

## Reading the result as a table

When the numbers matter more than the picture, the usual tools apply, because the output is a pandas frame. Here are the comparison topics ranked by their average share.

```python exec="1" source="block" session="comparing-topics"
comp = cmp[cmp["query_type"] == "comparison"]
ranked = (comp[["abridged_query", "average_comparison_percentage"]]
          .drop_duplicates()
          .sort_values("average_comparison_percentage", ascending=False))
out(ranked)
```
