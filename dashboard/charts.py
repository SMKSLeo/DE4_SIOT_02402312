"""Altair charts with personal noise bands."""

from __future__ import annotations

import math

import altair as alt
import pandas as pd

from honestsignal.baseline import kalman_track


def cmj_trend(sessions: pd.DataFrame, te: float) -> alt.Chart:
    """Session means with 95 % error bars from typical error, and the Kalman level with its band."""
    s = sessions.dropna(subset=["mean_cm"]).copy()
    s["date"] = pd.to_datetime(s["date"])
    s["n_jumps"] = s["n_jumps"].clip(lower=1)
    s["err"] = 1.96 * te / s["n_jumps"].map(math.sqrt)
    s["lo"], s["hi"] = s["mean_cm"] - s["err"], s["mean_cm"] + s["err"]
    base = alt.Chart(s).encode(x=alt.X("date:T", title=None))
    layers = []
    if len(s) >= 2:
        k = kalman_track(s.rename(columns={"date": "date"}), te=te)
        k["lo"], k["hi"] = k["level"] - 1.96 * k["level_sd"], k["level"] + 1.96 * k["level_sd"]
        kb = alt.Chart(k).encode(x="date:T")
        layers += [
            kb.mark_area(opacity=0.15, color="#4c78a8").encode(y="lo:Q", y2="hi:Q"),
            kb.mark_line(color="#4c78a8").encode(
                y=alt.Y("level:Q", title="CMJ height (cm)", scale=alt.Scale(zero=False))
            ),
        ]
    layers += [
        base.mark_rule(color="#888").encode(y="lo:Q", y2="hi:Q"),
        base.mark_point(filled=True, size=60, color="#222").encode(
            y=alt.Y("mean_cm:Q", scale=alt.Scale(zero=False)),
            tooltip=[
                alt.Tooltip("date:T"),
                alt.Tooltip("mean_cm:Q", format=".1f", title="mean (cm)"),
                alt.Tooltip("n_jumps:Q", title="jumps"),
                alt.Tooltip("err:Q", format=".1f", title="± 95 %"),
            ],
        ),
    ]
    return alt.layer(*layers).properties(height=260)


def line_with_band(df: pd.DataFrame, x: str, y: str, title: str, window: int = 7) -> alt.Chart:
    d = df.dropna(subset=[y]).copy()
    d[x] = pd.to_datetime(d[x])
    roll = d[y].rolling(window, min_periods=3)
    d["mean"] = roll.mean().shift(1)
    d["lo"], d["hi"] = d["mean"] - 1.5 * roll.std().shift(1), d["mean"] + 1.5 * roll.std().shift(1)
    base = alt.Chart(d).encode(x=alt.X(f"{x}:T", title=None))
    return alt.layer(
        base.mark_area(opacity=0.15, color="#999").encode(y="lo:Q", y2="hi:Q"),
        base.mark_line(point=True, color="#222").encode(
            y=alt.Y(f"{y}:Q", title=title, scale=alt.Scale(zero=False)), tooltip=[f"{x}:T", f"{y}:Q"]
        ),
    ).properties(height=180)


def bland_altman(pairs: pd.DataFrame) -> alt.Chart:
    p = pairs.dropna(subset=["node_cm", "video_cm"]).copy()
    p["mean"] = (p["node_cm"] + p["video_cm"]) / 2
    p["diff"] = p["node_cm"] - p["video_cm"]
    bias, sd = p["diff"].mean(), p["diff"].std(ddof=1)
    rules = pd.DataFrame(
        {"y": [bias, bias - 1.96 * sd, bias + 1.96 * sd], "label": ["bias", "-1.96 SD", "+1.96 SD"]}
    )
    pts = (
        alt.Chart(p)
        .mark_point(filled=True)
        .encode(
            x=alt.X("mean:Q", title="mean of node and video (cm)", scale=alt.Scale(zero=False)),
            y=alt.Y("diff:Q", title="node − video (cm)"),
            color=alt.Color("day:N", title="day"),
        )
    )
    lines = (
        alt.Chart(rules)
        .mark_rule(strokeDash=[4, 3])
        .encode(y="y:Q", tooltip=["label", alt.Tooltip("y:Q", format=".2f")])
    )
    return (pts + lines).properties(height=260)
