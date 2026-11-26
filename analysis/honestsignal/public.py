"""De-identified, publishable copies of the data (data/public/).

The coursework asks for an accessible link to the supporting code and data.
The database holds personal and health data, so what leaves it is rebuilt
here from an allowlist, never by dropping columns from a full export:

- pseudonymous athlete code only (A01); no names, no team, no device ids;
- calendar dates only: no clock times, time zones or places, which would
  reveal daily routine and travel;
- no free text (notes, pain location, raw check-in messages, context);
- no body weight, no WHOOP data beyond the daily metrics the analysis uses,
  and nothing from the OAuth or device tables;
- internal identifiers (session UUIDs) replaced by S01, S02, ... in date order.

``check_public`` is the gate every file passes before it is written: exact
column set, ISO dates, valid athlete codes, and no value that looks like a
clock time, an e-mail address, a UUID or a URL.
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

COLUMNS: dict[str, list[str]] = {
    "cmj_myjumplab_history.csv": ["athlete", "date", "jump", "flight_ms", "height_cm", "include", "flags"],
    "cmj_sessions.csv": [
        "athlete",
        "date",
        "session",
        "source",
        "seq",
        "duration_s",
        "odr_measured_hz",
        "fifo_overflows",
        "calibration_sd_g",
        "battery_pct_start",
        "battery_pct_end",
        "upload_latency_s",
    ],
    "cmj_jumps.csv": [
        "athlete",
        "date",
        "session",
        "source",
        "jump",
        "flight_ms",
        "height_cm",
        "ttt_ms",
        "propulsion_peak_g",
        "landing_peak_g",
        "flags",
    ],
    "checkins.csv": [
        "athlete",
        "date",
        "sleep",
        "stress",
        "fatigue",
        "soreness",
        "sharpness",
        "rhr_bpm",
        "rhr_source",
    ],
    "training.csv": ["athlete", "date", "kind", "intent", "duration_min", "srpe", "load_au"],
    "whoop_daily.csv": [
        "athlete",
        "date",
        "recovery_pct",
        "hrv_rmssd_ms",
        "rhr_bpm",
        "sleep_h",
        "sleep_performance_pct",
        "strain",
    ],
    "coach_decisions.csv": ["athlete", "date", "decision"],
}

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ATHLETE = re.compile(r"^[A-Z]{1,3}[0-9]{2}$")
_FORBIDDEN = {
    "clock time": re.compile(r"\b\d{1,2}:\d{2}\b"),
    "e-mail address": re.compile(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", re.I),
    "UUID": re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I),
    "URL": re.compile(r"https?://", re.I),
}


class NotPublishable(ValueError):
    pass


def check_public(df: pd.DataFrame, name: str) -> None:
    """Raise NotPublishable unless df is fit for data/public/<name>."""
    if name not in COLUMNS:
        raise NotPublishable(f"{name}: not a publishable table")
    if list(df.columns) != COLUMNS[name]:
        raise NotPublishable(f"{name}: columns {list(df.columns)} != {COLUMNS[name]}")
    bad_dates = [d for d in df["date"].astype(str) if not _DATE.match(d)]
    if bad_dates:
        raise NotPublishable(f"{name}: dates must be YYYY-MM-DD, got {bad_dates[:3]}")
    bad_codes = sorted({a for a in df["athlete"].astype(str) if not _ATHLETE.match(a)})
    if bad_codes:
        raise NotPublishable(f"{name}: athlete must be a pseudonymous code, got {bad_codes[:3]}")
    for col in df.columns:
        if df[col].dtype != object:
            continue
        for value in df[col].dropna().astype(str):
            for what, pattern in _FORBIDDEN.items():
                if pattern.search(value):
                    raise NotPublishable(f"{name}: column {col} holds a {what}: {value[:40]!r}")


def write_public(df: pd.DataFrame, name: str, folder: Path) -> Path:
    check_public(df, name)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    df.to_csv(path, index=False, lineterminator="\n")
    return path


def _london_date(ts: pd.Series) -> pd.Series:
    t = pd.to_datetime(ts, utc=True, format="ISO8601")
    return t.dt.tz_convert("Europe/London").dt.date.astype(str)


def myjumplab_history(rows: list[dict]) -> pd.DataFrame:
    """Cleaned My Jump Lab rows (honestsignal.myjumplab) -> publishable history."""
    df = pd.DataFrame(rows)
    out = pd.DataFrame(
        {
            "athlete": df["athlete"],
            "date": df["session_date_local"],
            "jump": df["idx"].astype(int),
            "flight_ms": df["flight_ms"],
            "height_cm": df["height_cm"],
            "include": df["include"].astype(int),
            "flags": df["flags"].fillna("").astype(str),
        }
    )
    return out.sort_values(["date", "jump"]).reset_index(drop=True)


def session_labels(sessions: pd.DataFrame) -> dict[str, str]:
    """UUID -> S01, S02, ... in time order (stable for a given database)."""
    order = sessions.assign(_t=pd.to_datetime(sessions["at"], utc=True, format="ISO8601")).sort_values(
        ["_t", "id"]
    )
    return {sid: f"S{k:02d}" for k, sid in enumerate(order["id"], start=1)}


def cmj_tables(
    sessions: pd.DataFrame, jumps: pd.DataFrame, codes: dict[str, str]
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """cmj_sessions / cmj_jumps rows from the database -> publishable tables.

    sessions needs id, athlete_id, source, started_at, received_at, seq,
    duration_s, odr_measured_hz, fifo_overflows, calibration_sd_g,
    battery_pct_start, battery_pct_end; codes maps athlete_id -> code.
    """
    s = sessions.copy()
    s["at"] = s["started_at"].where(s["started_at"].notna(), s["received_at"])
    labels = session_labels(s)
    started = pd.to_datetime(s["started_at"], utc=True, format="ISO8601")
    received = pd.to_datetime(s["received_at"], utc=True, format="ISO8601")
    ended = started + pd.to_timedelta(s["duration_s"].astype(float), unit="s")
    latency = (received - ended).dt.total_seconds()
    out_s = pd.DataFrame(
        {
            "athlete": s["athlete_id"].map(codes),
            "date": _london_date(s["at"]),
            "session": s["id"].map(labels),
            "source": s["source"],
            "seq": s["seq"],
            "duration_s": s["duration_s"],
            "odr_measured_hz": s["odr_measured_hz"],
            "fifo_overflows": s["fifo_overflows"],
            "calibration_sd_g": s["calibration_sd_g"],
            "battery_pct_start": s["battery_pct_start"],
            "battery_pct_end": s["battery_pct_end"],
            # only meaningful for node sets with a real clock
            "upload_latency_s": latency.where((s["source"] == "node") & started.notna()).round(2),
        }
    )
    meta = out_s[["athlete", "date", "session"]].set_axis(s["id"].to_numpy(), axis=0)
    out_s = out_s.sort_values(["date", "session"])
    j = jumps.join(meta, on="session_id", how="inner")
    out_j = pd.DataFrame(
        {
            "athlete": j["athlete"],
            "date": j["date"],
            "session": j["session"],
            "source": j["source"],
            "jump": j["idx"].astype(int),
            "flight_ms": j["flight_ms"],
            "height_cm": j["height_cm"],
            "ttt_ms": j.get("ttt_ms"),
            "propulsion_peak_g": j.get("propulsion_peak_g"),
            "landing_peak_g": j.get("landing_peak_g"),
            "flags": j["flags"].astype(int),
        }
    ).sort_values(["date", "session", "source", "jump"])
    return out_s.reset_index(drop=True), out_j.reset_index(drop=True)


def checkins(df: pd.DataFrame, codes: dict[str, str]) -> pd.DataFrame:
    """checkins rows -> the five 1-5 items and resting HR; weight, pain and text dropped."""
    out = pd.DataFrame({"athlete": df["athlete_id"].map(codes), "date": df["day"].astype(str)})
    for c in ("sleep", "stress", "fatigue", "soreness", "sharpness", "rhr_bpm", "rhr_source"):
        out[c] = df[c]
    return out.sort_values("date").reset_index(drop=True)


def training(df: pd.DataFrame, codes: dict[str, str]) -> pd.DataFrame:
    out = pd.DataFrame({"athlete": df["athlete_id"].map(codes), "date": df["day"].astype(str)})
    for c in ("kind", "intent", "duration_min", "srpe", "load_au"):
        out[c] = df[c]
    return out.sort_values(["date", "kind"]).reset_index(drop=True)


def whoop_daily(daily: pd.DataFrame, code: str) -> pd.DataFrame:
    """honestsignal.whoop.daily_metrics output -> publishable daily table."""
    out = pd.DataFrame({"athlete": code, "date": daily["day"].astype(str)})
    for c in COLUMNS["whoop_daily.csv"][2:]:
        out[c] = daily[c].round(2) if c in daily else None
    return out.sort_values("date").reset_index(drop=True)


def coach_decisions(df: pd.DataFrame, codes: dict[str, str]) -> pd.DataFrame:
    out = pd.DataFrame(
        {"athlete": df["athlete_id"].map(codes), "date": df["day"].astype(str), "decision": df["decision"]}
    )
    return out.sort_values("date").reset_index(drop=True)
