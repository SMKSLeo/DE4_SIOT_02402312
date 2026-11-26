"""Post-session log: planned vs actual effort, load, contacts and intent."""

import streamlit as st

import data

st.title("Training log")
st.caption(
    "About 30 minutes after the session. sRPE on the CR-10 scale (Foster et al. 2001); load = sRPE × minutes."
)

INTENTS = [
    "strength",
    "max_power",
    "speed",
    "high_volume",
    "technique",
    "recovery",
    "game",
    "conditioning",
    "test",
]
CR10 = {
    0: "rest",
    1: "very easy",
    2: "easy",
    3: "moderate",
    4: "somewhat hard",
    5: "hard",
    7: "very hard",
    10: "maximal",
}

with st.form("training"):
    a, b, c = st.columns(3)
    day = a.date_input("Day", value=data.today())
    kind = b.selectbox("Session", ["gym", "basketball", "game", "conditioning", "other"])
    intent = c.selectbox(
        "Intent", INTENTS, help="Heavy intents make next-day dips expected rather than alarming"
    )
    a, b, c, d_ = st.columns(4)
    planned = a.slider("Planned RPE", 0, 10, 6)
    srpe = b.slider("Session RPE (actual)", 0, 10, 6, help=", ".join(f"{k} {v}" for k, v in CR10.items()))
    duration = c.number_input("Duration (min)", 0, 600, 75)
    contacts = d_.number_input("Jumps / landings", 0, 2000, 0)
    prs = st.slider("Perceived recovery before the session (0-10)", 0, 10, 7)
    exercises = st.text_area("Exercises (sets × reps × load)", placeholder="Squat 102.5 kg × 8 × 4 @ RPE 8-9")
    notes = st.text_input("Notes")
    if st.form_submit_button("Save", type="primary"):
        data.save(
            "training_sessions",
            {
                "day": day.isoformat(),
                "kind": kind,
                "intent": intent,
                "planned_rpe": planned,
                "srpe": srpe,
                "duration_min": duration,
                "contacts": int(contacts),
                "prs": prs,
                "exercises": {"text": exercises} if exercises else None,
                "notes": notes or None,
            },
        )
        st.success(f"Saved: {srpe * duration:.0f} AU")
        if srpe - planned >= 2:
            st.info("Actual effort was well above plan: worth a note for the coach.")

t = data.load()["training"]
if not t.empty:
    t = t.copy()
    t["load_au"] = t["srpe"] * t["duration_min"]
    st.dataframe(
        t.sort_values("day", ascending=False)[
            ["day", "kind", "intent", "planned_rpe", "srpe", "duration_min", "load_au", "contacts"]
        ].head(20),
        hide_index=True,
    )
