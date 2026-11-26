"""Coach view: today's signals against personal noise, and the decision."""

import json

import pandas as pd
import streamlit as st

import charts
import data
from honestsignal.constants import TE_WITHIN_SESSION_CM
from honestsignal.readiness import DECISIONS, summarise_day

d = data.load()
st.title("Today")

sessions, checkins, training, whoop = d["cmj_sessions"], d["checkins"], d["training"], d["whoop"]
candidates = pd.concat(
    [
        pd.to_datetime(sessions.get("date", pd.Series(dtype=str))),
        pd.to_datetime(checkins.get("day", pd.Series(dtype=str))),
    ]
).dropna()
default_day = candidates.max().date() if not candidates.empty else data.today()
day = st.date_input("Day", value=default_day)

summary = summarise_day(
    day, cmj_sessions=sessions, checkins=checkins, training=training, whoop=whoop, te_cmj=TE_WITHIN_SESSION_CM
)
flag = summary.flagged()
(st.warning if flag else st.success)(summary.headline)

COLOURS = {
    "worse": "🔴",
    "better": "🟢",
    "normal": "⚪",
    "collecting data": "⏳",
    "no data": "—",
    "info": "ℹ️",
}
cols = st.columns(max(len(summary.signals), 1))
for col, s in zip(cols, summary.signals, strict=False):
    with col:
        value = "—" if s.value is None else f"{s.value:.1f}"
        delta = None if s.delta is None else f"{s.delta:+.1f} vs baseline"
        st.metric(s.domain, value, delta, delta_color="inverse" if s.domain != "CMJ" else "normal")
        status = f"{COLOURS.get(s.status, '')} {s.status if s.status != 'info' else 'context'}"
        if s.expected:
            status += " · expected after a heavy session"
        st.caption(status)
        if s.threshold is not None:
            st.caption(f"noise threshold ±{s.threshold:.1f}")
        st.caption(s.detail)

st.subheader("CMJ: session means with 95 % noise bars, and the estimated level")
if sessions.empty:
    st.info("No CMJ sessions yet.")
else:
    st.altair_chart(charts.cmj_trend(sessions, TE_WITHIN_SESSION_CM), use_container_width=True)
    st.caption(
        f"Bars: ±1.96 × {TE_WITHIN_SESSION_CM} cm / √n (typical error of the mean). "
        "Line and band: Kalman estimate of the underlying level (inverse-variance update)."
    )

left, right = st.columns(2)
with left:
    if not checkins.empty:
        from honestsignal.checkin import wellness_composite

        c = checkins.copy()
        c["composite"] = [wellness_composite(r) for r in c.to_dict("records")]
        st.altair_chart(
            charts.line_with_band(c, "day", "composite", "Wellness (5–25, higher = worse)"),
            use_container_width=True,
        )
with right:
    src = whoop if (not whoop.empty and "rhr_bpm" in whoop) else checkins
    if not src.empty and "rhr_bpm" in src:
        st.altair_chart(
            charts.line_with_band(src, "day", "rhr_bpm", "Resting HR (bpm)"), use_container_width=True
        )

st.subheader("Decision")
st.caption("The system shows the evidence; the coach decides. The decision is saved with what was on screen.")
reason = st.text_input("Reason (optional)")
buttons = st.columns(len(DECISIONS))
for b, decision in zip(buttons, DECISIONS, strict=False):
    if b.button(decision.capitalize(), use_container_width=True):
        snapshot = {
            "headline": summary.headline,
            "signals": [
                {
                    "domain": s.domain,
                    "value": s.value,
                    "delta": s.delta,
                    "status": s.status,
                    "expected": s.expected,
                }
                for s in summary.signals
            ],
        }
        data.save(
            "coach_decisions",
            {
                "day": day.isoformat(),
                "decision": decision,
                "reason": reason or None,
                "summary": json.loads(json.dumps(snapshot, default=float)),
                "decided_at": pd.Timestamp.now(tz="UTC").isoformat(),
            },
        )
        st.success(f"Saved: {decision}")
if not d["decisions"].empty:
    st.dataframe(d["decisions"][["day", "decision", "reason", "decided_at"]].head(10), hide_index=True)
