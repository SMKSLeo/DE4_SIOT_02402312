"""Data quality: device health, sampling, uploads, completeness."""

import pandas as pd
import streamlit as st

import data

d = data.load()
st.title("Data quality")

ev = d["device_events"]
st.subheader("Device self-tests")
if ev.empty:
    st.info("No self-test uploaded yet.")
else:
    rows = []
    for _, e in ev.iterrows():
        p = e["payload"] if isinstance(e["payload"], dict) else {}
        checks = p.get("checks", {})
        rows.append(
            {
                "received": e["received_at"],
                "device": e["device_id"],
                "odr_hz": p.get("odr_hz"),
                "gravity_g": p.get("gravity_g"),
                "passed": sum(1 for c in checks.values() if c.get("v") == "PASS"),
                "checks": len(checks),
            }
        )
    st.dataframe(pd.DataFrame(rows), hide_index=True)

s = d["cmj_sessions"]
st.subheader("Sampling and uploads")
if not s.empty:
    cols = [c for c in ["date", "source", "n_jumps", "odr_measured_hz", "fifo_overflows"] if c in s]
    st.dataframe(s.sort_values("date", ascending=False)[cols], hide_index=True)
    if "odr_measured_hz" in s and s["odr_measured_hz"].notna().any():
        st.caption(
            f"Measured sample rate: mean {s['odr_measured_hz'].mean():.2f} Hz, "
            f"range {s['odr_measured_hz'].min():.2f}–{s['odr_measured_hz'].max():.2f} Hz "
            "(heights use each set's own rate)."
        )

st.subheader("Check-in completeness")
c = d["checkins"]
if not c.empty:
    days = pd.to_datetime(c["day"])
    span = (days.max() - days.min()).days + 1
    st.metric("Days with a check-in", f"{days.nunique()}/{span}", f"{100 * days.nunique() / span:.0f} %")
    last14 = days[days > days.max() - pd.Timedelta(days=14)].nunique()
    st.caption(f"Last 14 days: {last14}/14")
