"""HonestSignal coach and athlete dashboard (Streamlit).

    streamlit run dashboard/app.py

Runs on synthetic demo data unless SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY
are set (environment or .streamlit/secrets.toml). Deploy as a private
Streamlit Community Cloud app and invite viewers by email.
"""

import streamlit as st

import data

st.set_page_config(page_title="HonestSignal", page_icon="📈", layout="wide")

with st.sidebar:
    st.markdown("### HonestSignal")
    st.caption("Real change, not noise.")
    st.session_state.athlete = st.selectbox("Athlete", ["A01"], help="Pseudonymous code")
    if data.is_demo():
        st.warning("Demo mode: synthetic data. Set Supabase secrets to use real data.", icon="🧪")

pages = [
    st.Page("views/today.py", title="Today", icon="🧭", default=True),
    st.Page("views/checkin.py", title="Check-in", icon="📝"),
    st.Page("views/training.py", title="Training log", icon="🏋️"),
    st.Page("views/jumps.py", title="Jumps & validation", icon="📏"),
    st.Page("views/quality.py", title="Data quality", icon="🛠️"),
]
st.navigation(pages).run()
