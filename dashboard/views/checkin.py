"""Athlete view: daily check-in by pasting the usual message, or by form."""

import datetime as dt

import streamlit as st

import data
from honestsignal.checkin import parse_checkin

st.title("Daily check-in")
st.caption(
    "Morning, before training. Scales: sleep, stress, fatigue, soreness 1 = best, 5 = worst; "
    "sharpness 1 = worst, 5 = best."
)

tab_paste, tab_form = st.tabs(["Paste message", "Form"])

with tab_paste:
    text = st.text_area(
        "Paste the check-in message",
        height=220,
        placeholder="日期：11/26/2026\n（1-5分）睡眠质量：2\n...\n静息心率：49次/分钟\n体重：87.0kg",
    )
    if text:
        res = parse_checkin(text, received=dt.datetime.now())
        for w in res.warnings:
            st.warning(w)
        for e in res.errors:
            st.error(e)
        st.json(res.values)
        if res.ok and st.button("Save check-in", type="primary"):
            row = {k: v for k, v in res.values.items()}
            row.update(raw_text=text, parse_warnings=res.warnings or None, rhr_source="manual")
            data.save("checkins", row, upsert_on="athlete_id,day")
            st.success(f"Saved for {row['day']}")

with tab_form:
    with st.form("checkin"):
        day = st.date_input("Day", value=data.today())
        c1, c2, c3, c4, c5 = st.columns(5)
        sleep = c1.select_slider("Sleep quality", options=[1, 2, 3, 4, 5], value=2, help="1 best, 5 worst")
        stress = c2.select_slider("Stress", options=[1, 2, 3, 4, 5], value=2, help="1 best, 5 worst")
        fatigue = c3.select_slider("Fatigue", options=[1, 2, 3, 4, 5], value=2, help="1 best, 5 worst")
        soreness = c4.select_slider("Soreness", options=[1, 2, 3, 4, 5], value=2, help="1 best, 5 worst")
        sharpness = c5.select_slider("Sharpness", options=[1, 2, 3, 4, 5], value=3, help="1 worst, 5 best")
        a, b, c = st.columns(3)
        rhr = a.number_input(
            "Resting HR (bpm)",
            min_value=30,
            max_value=120,
            value=50,
            help="Lying down, 5 min after waking: lowest value (PZP)",
        )
        weight = b.number_input("Weight (kg)", min_value=40.0, max_value=160.0, value=87.0, step=0.1)
        pain = c.slider("Pain (0-10)", 0, 10, 0)
        pain_loc = st.text_input("Pain location", disabled=False)
        notes = st.text_input("Notes")
        if st.form_submit_button("Save", type="primary"):
            data.save(
                "checkins",
                {
                    "day": day.isoformat(),
                    "sleep": sleep,
                    "stress": stress,
                    "fatigue": fatigue,
                    "soreness": soreness,
                    "sharpness": sharpness,
                    "rhr_bpm": float(rhr),
                    "rhr_source": "manual",
                    "weight_kg": float(weight),
                    "pain": pain,
                    "pain_location": pain_loc or None,
                    "notes": notes or None,
                },
                upsert_on="athlete_id,day",
            )
            st.success(f"Saved for {day}")
