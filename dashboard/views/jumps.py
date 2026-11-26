"""CMJ detail: jumps per session, quality flags, node-vs-video agreement."""

import pandas as pd
import streamlit as st

import charts
import data
from honestsignal.agreement import bland_altman, go_no_go
from honestsignal.constants import TE_WITHIN_SESSION_CM
from honestsignal.detector import JumpFlag
from honestsignal.reliability import combined_error, mdc

d = data.load()
st.title("Jumps & validation")

sessions, jumps = d["cmj_sessions"], d["cmj_jumps"]
if sessions.empty:
    st.info("No sessions yet.")
    st.stop()

pick = st.selectbox(
    "Session",
    sessions.sort_values("date", ascending=False)["session_id"],
    format_func=lambda s: f"{sessions.set_index('session_id').loc[s, 'date']}  ({s[:8]})",
)
js = jumps[jumps["session_id"] == pick].copy()
if not js.empty:
    js["flags_text"] = (
        js["flags"]
        .fillna(0)
        .astype(int)
        .map(lambda f: ", ".join(flag.name.lower() for flag in JumpFlag if f & flag) or "ok")
    )
    st.dataframe(
        js.sort_values(["source", "idx"])[
            ["source", "idx", "height_cm", "flight_ms", "ttt_ms", "flags_text"]
        ],
        hide_index=True,
    )

st.subheader("Node vs video (Bland–Altman)")
pairs = d.get("pairs", pd.DataFrame())
pairs = pairs.dropna(subset=["node_cm", "video_cm"]) if not pairs.empty else pairs
if len(pairs) < 3:
    st.info("Needs at least three jumps measured by both the node and 240 fps video.")
else:
    ba = bland_altman(pairs["node_cm"].to_numpy(), pairs["video_cm"].to_numpy())
    a, b, c, e = st.columns(4)
    a.metric(
        "Bias (node − video)", f"{ba.bias:+.2f} cm", help="Calibration constant, not a failure criterion"
    )
    b.metric("SD of differences", f"{ba.sd:.2f} cm", help="Go/no-go: ≤ 2.0 cm")
    c.metric("95 % limits of agreement", f"{ba.loa_low:+.1f} / {ba.loa_high:+.1f}")
    per_jump = combined_error(TE_WITHIN_SESSION_CM, ba.sd)
    e.metric(
        "6-jump MDC with node",
        f"{mdc(per_jump, 6):.1f} cm",
        help=f"Video alone: {mdc(TE_WITHIN_SESSION_CM, 6):.1f} cm",
    )
    st.altair_chart(charts.bland_altman(pairs), use_container_width=True)
    node_jumps = jumps[jumps["source"] == "node"]
    video_jumps = jumps[jumps["source"] == "video"]
    decision = go_no_go(pairs, detected=len(pairs), attempted=max(len(video_jumps), len(pairs)))
    (st.success if decision.go else st.error)(
        "GO" if decision.go else "NO-GO: " + "; ".join(decision.reasons)
    )
    st.caption(f"{len(node_jumps)} node jumps, {len(video_jumps)} video labels, {decision.days} days.")
