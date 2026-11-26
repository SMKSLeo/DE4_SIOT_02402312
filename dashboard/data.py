"""Data access for the dashboard: Supabase when configured, demo data otherwise."""

from __future__ import annotations

import datetime as dt
import os
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis"))

from honestsignal.store import SupabaseRest  # noqa: E402

from demo import demo_data  # noqa: E402


def _client() -> SupabaseRest | None:
    url = key = None
    try:
        url = st.secrets.get("SUPABASE_URL")
        key = st.secrets.get("SUPABASE_SECRET_KEY") or st.secrets.get("SUPABASE_SERVICE_ROLE_KEY")
    except Exception:  # no secrets.toml
        pass
    url = url or os.environ.get("SUPABASE_URL")
    key = key or os.environ.get("SUPABASE_SECRET_KEY") or os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    return SupabaseRest(url.rstrip("/"), key) if url and key else None


def athlete_code() -> str:
    return st.session_state.get("athlete", "A01")


def is_demo() -> bool:
    return _client() is None


@st.cache_data(ttl=60, show_spinner=False)
def _load_remote(code: str) -> dict[str, pd.DataFrame]:
    db = _client()
    a = db.select("athletes", {"select": "id", "code": f"eq.{code}"})
    if a.empty:
        return {}
    aid = a["id"].iloc[0]
    flt = {"athlete_id": f"eq.{aid}"}
    sessions = db.select("cmj_session_summary", {"select": "*", **flt, "order": "at"})
    if not sessions.empty:
        sessions = sessions.rename(columns={"day": "date"})
    ids = ",".join(sessions["session_id"]) if not sessions.empty else ""
    jumps = db.select("cmj_jumps", {"select": "*", "session_id": f"in.({ids})"}) if ids else pd.DataFrame()
    whoop_raw = db.select("whoop_records", {"select": "kind,payload,start_at,end_at", **flt})
    return {
        "cmj_sessions": sessions,
        "cmj_jumps": jumps,
        "checkins": db.select("checkins", {"select": "*", **flt, "order": "day"}),
        "training": db.select("training_sessions", {"select": "*", **flt, "order": "day"}),
        "whoop": _whoop_daily(whoop_raw),
        "device_events": db.select(
            "device_events", {"select": "*", "order": "received_at.desc", "limit": "50"}
        ),
        "decisions": db.select("coach_decisions", {"select": "*", **flt, "order": "decided_at.desc"}),
        "pairs": db.select("jump_pairs", {"select": "*", **flt}),
        "_athlete_id": pd.DataFrame({"id": [aid]}),
    }


def _whoop_daily(raw: pd.DataFrame) -> pd.DataFrame:
    if raw.empty:
        return pd.DataFrame(columns=["day"])
    from honestsignal.whoop import daily_metrics

    by = {k: [r for r in raw[raw["kind"] == k]["payload"]] for k in ("recovery", "sleep", "cycle")}
    return daily_metrics(by["recovery"], by["sleep"], by["cycle"])


def load() -> dict[str, pd.DataFrame]:
    if is_demo():
        if "demo" not in st.session_state:
            st.session_state.demo = demo_data()
        data = st.session_state.demo
        jumps = data["cmj_jumps"]
        if not jumps.empty and "pairs" not in data:
            n = jumps[jumps.source == "node"].set_index(["session_id", "idx"])
            v = jumps[jumps.source == "video"].set_index(["session_id", "idx"])
            p = n[["height_cm"]].join(v[["height_cm"]], lsuffix="_n", rsuffix="_v", how="inner").reset_index()
            p["day"] = p["session_id"].str.replace("demo-", "", regex=False)
            data["pairs"] = p.rename(columns={"height_cm_n": "node_cm", "height_cm_v": "video_cm"})
        return data
    return _load_remote(athlete_code())


def save(table: str, row: dict, upsert_on: str | None = None) -> None:
    """Insert into Supabase, or append to the in-memory demo data."""
    if is_demo():
        key = {"checkins": "checkins", "training_sessions": "training", "coach_decisions": "decisions"}[table]
        df = st.session_state.demo[key]
        if upsert_on == "athlete_id,day" and not df.empty:
            df = df[df["day"] != row["day"]]
        st.session_state.demo[key] = pd.concat([df, pd.DataFrame([row])], ignore_index=True)
        return
    data = _load_remote(athlete_code())
    row = {**row, "athlete_id": data["_athlete_id"]["id"].iloc[0]}
    _client().insert(table, row, upsert_on=upsert_on)
    _load_remote.clear()


def today() -> dt.date:
    return dt.date.today()
