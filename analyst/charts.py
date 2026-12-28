"""Step 2: draw charts from query results.

The model picks the chart type and the columns. It never supplies the numbers:
those always come from the database, so a chart cannot contain an invented value.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from .data import DataError

# Colour-blind-safe order. Colours are assigned in this order and never repeated.
PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
MAX_SERIES = {"bar": 8, "line": 8, "scatter": 3}
QUIET = "#9dc8f7"  # bars that are only there for comparison
INK, MUTED, GRID = "#191919", "#666666", "#ececec"


def _short(value: float) -> str:
    return f"{value:,.0f}" if abs(value) >= 1000 else f"{value:.4g}"


def build_chart(
    frame: pd.DataFrame,
    kind: str,
    title: str,
    x: str,
    y: str,
    series: str | None = None,
    highlight: str | None = None,
) -> go.Figure:
    if kind not in MAX_SERIES:
        raise DataError(f"kind must be one of {sorted(MAX_SERIES)}.")
    if frame.empty:
        raise DataError("The query returned no rows, so there is nothing to draw.")
    for column in filter(None, (x, y, series)):
        if list(frame.columns).count(column) != 1:
            raise DataError(f'Column "{column}" must appear once. Got: {list(frame.columns)}')
    try:
        frame = frame.assign(**{y: pd.to_numeric(frame[y])})
    except (ValueError, TypeError) as error:
        raise DataError(f'Column "{y}" is not numeric.') from error

    if highlight is not None:
        if kind != "bar" or series is not None:
            raise DataError("highlight only works on a bar chart without series.")
        if highlight not in set(frame[x].astype(str)):
            raise DataError(f'highlight "{highlight}" is not a value in column "{x}".')

    groups = [(None, frame)] if series is None else list(frame.groupby(series, sort=False))
    if len(groups) > MAX_SERIES[kind]:
        raise DataError(
            f"{len(groups)} series is too many for {kind} (max {MAX_SERIES[kind]}). "
            "Keep the largest ones in SQL."
        )

    figure = go.Figure()
    for colour, (name, rows) in zip(PALETTE, groups, strict=False):
        label = "" if name is None else str(name)
        common = {"x": rows[x], "y": rows[y], "name": label}
        common["hovertemplate"] = "%{x}<br><b>%{y:,.4~g}</b><extra>" + label + "</extra>"
        if kind == "bar":
            colours, labels = colour, None
            if highlight is not None:
                chosen = rows[x].astype(str) == highlight
                colours = [colour if match else QUIET for match in chosen]
                labels = [
                    f"<b>{_short(value)}</b>" if match else ""
                    for match, value in zip(chosen, rows[y], strict=True)
                ]
            figure.add_bar(
                **common,
                marker={"color": colours, "cornerradius": 4},
                text=labels,
                textposition="outside",
                textangle=0,
                textfont={"size": 13},
                constraintext="none",
                cliponaxis=False,
            )
        elif kind == "line":
            figure.add_scatter(
                **common,
                mode="lines+markers",
                line={"color": colour, "width": 2},
                marker={"size": 8},
            )
        else:
            figure.add_scatter(
                **common,
                mode="markers",
                marker={"color": colour, "size": 9, "line": {"color": "white", "width": 2}},
            )

    figure.update_layout(
        title={
            "text": f"<b>{title}</b>",
            "x": 0,
            "xanchor": "left",
            "font": {"size": 16},
            "subtitle": {"text": y, "font": {"size": 13, "color": MUTED}},
        },
        font={"color": INK, "size": 13},
        plot_bgcolor="white",
        paper_bgcolor="white",
        showlegend=series is not None,
        legend={"orientation": "h", "x": 0, "y": -0.15, "yanchor": "top"},
        bargap=0.35,
        margin={"t": 70, "l": 10, "r": 10, "b": 10},
        height=340,
        hovermode="x unified" if kind == "line" else "closest",
    )
    # Whole-number bar labels such as months are names, not a continuous scale.
    figure.update_xaxes(
        title=x if kind == "scatter" else None,
        automargin=True,
        color=MUTED,
        showgrid=False,
        type="category" if kind == "bar" else None,
    )
    figure.update_yaxes(automargin=True, color=MUTED, gridcolor=GRID, zerolinecolor=GRID)
    if kind == "bar":
        figure.update_yaxes(rangemode="tozero")
    return figure
