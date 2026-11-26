"""Publishable data: allowlisted columns, dates only, no identifiers or free text."""

import pandas as pd
import pytest
from honestsignal import public

ATHLETE_ID = "0b6f7a3e-1111-4c2a-9a77-1d2b8f0c5a10"
CODES = {ATHLETE_ID: "A01"}


def history_rows():
    return [
        {
            "athlete": "A01",
            "session_date_local": "2026-09-06",
            "idx": 2,
            "flight_ms": 650.42,
            "height_cm": 51.88,
            "include": 1,
            "flags": "",
            "ts_local": "2026-09-06 18:46",
            "tz": "Asia/Shanghai",
            "note": "x",
        },
        {
            "athlete": "A01",
            "session_date_local": "2026-09-06",
            "idx": 1,
            "flight_ms": 629.17,
            "height_cm": 48.54,
            "include": 1,
            "flags": None,
            "ts_local": "2026-09-06 18:44",
            "tz": "Asia/Shanghai",
            "note": "",
        },
    ]


def test_history_keeps_only_allowlisted_columns(tmp_path):
    df = public.myjumplab_history(history_rows())
    assert list(df.columns) == public.COLUMNS["cmj_myjumplab_history.csv"]
    assert df["jump"].tolist() == [1, 2]
    text = public.write_public(df, "cmj_myjumplab_history.csv", tmp_path).read_text()
    assert "18:4" not in text and "Shanghai" not in text


@pytest.mark.parametrize(
    "column,value,message",
    [
        ("flags", "seen at 18:44", "clock time"),
        ("flags", ATHLETE_ID, "UUID"),
        ("flags", "leo@example.com", "e-mail"),
        ("flags", "https://example.com", "URL"),
        ("athlete", "Leo", "pseudonymous code"),
        ("date", "2026-09-06T18:44", "YYYY-MM-DD"),
    ],
)
def test_gate_rejects_identifying_values(column, value, message):
    df = public.myjumplab_history(history_rows())
    df[column] = df[column].astype(object)
    df.loc[0, column] = value
    with pytest.raises(public.NotPublishable, match=message):
        public.check_public(df, "cmj_myjumplab_history.csv")


def test_gate_rejects_extra_columns():
    df = public.myjumplab_history(history_rows()).assign(weight_kg=88.0)
    with pytest.raises(public.NotPublishable, match="columns"):
        public.check_public(df, "cmj_myjumplab_history.csv")


def test_cmj_tables_replace_ids_and_measure_upload_latency():
    sessions = pd.DataFrame(
        [
            {
                "id": "bbbbbbbb-0000-4000-8000-000000000002",
                "athlete_id": ATHLETE_ID,
                "source": "node",
                "started_at": "2026-11-28T10:00:00+00:00",
                "received_at": "2026-11-28T10:01:05+00:00",
                "seq": 2,
                "duration_s": 60.0,
                "odr_measured_hz": 805.2,
                "fifo_overflows": 0,
                "calibration_sd_g": 0.004,
                "battery_pct_start": 90,
                "battery_pct_end": 86,
            },
            {
                "id": "aaaaaaaa-0000-4000-8000-000000000001",
                "athlete_id": ATHLETE_ID,
                "source": "node",
                "started_at": "2026-11-27T17:30:00+00:00",
                "received_at": "2026-11-27T17:32:03+00:00",
                "seq": 1,
                "duration_s": 120.0,
                "odr_measured_hz": 805.1,
                "fifo_overflows": 0,
                "calibration_sd_g": 0.004,
                "battery_pct_start": 95,
                "battery_pct_end": 90,
            },
        ]
    )
    jumps = pd.DataFrame(
        [
            {
                "session_id": "aaaaaaaa-0000-4000-8000-000000000001",
                "source": "node",
                "idx": 1,
                "flight_ms": 670.0,
                "height_cm": 55.0,
                "ttt_ms": 800.0,
                "propulsion_peak_g": 2.1,
                "landing_peak_g": 5.0,
                "flags": 0,
            },
            {
                "session_id": "aaaaaaaa-0000-4000-8000-000000000001",
                "source": "video",
                "idx": 1,
                "flight_ms": 650.0,
                "height_cm": 51.8,
                "ttt_ms": None,
                "propulsion_peak_g": None,
                "landing_peak_g": None,
                "flags": 0,
            },
        ]
    )
    s, j = public.cmj_tables(sessions, jumps, CODES)
    assert s["session"].tolist() == ["S01", "S02"] and s["date"].tolist() == ["2026-11-27", "2026-11-28"]
    assert s["upload_latency_s"].tolist() == [3.0, 5.0]
    assert set(j["session"]) == {"S01"} and len(j) == 2
    public.check_public(s, "cmj_sessions.csv")
    public.check_public(j, "cmj_jumps.csv")


def test_checkins_drop_weight_pain_and_text():
    raw = pd.DataFrame(
        [
            {
                "athlete_id": ATHLETE_ID,
                "day": "2026-11-27",
                "sleep": 2,
                "stress": 2,
                "fatigue": 3,
                "soreness": 2,
                "sharpness": 4,
                "rhr_bpm": 52.0,
                "rhr_source": "whoop",
                "weight_kg": 88.0,
                "notes": "tight hamstring",
            }
        ]
    )
    df = public.checkins(raw, CODES)
    public.check_public(df, "checkins.csv")
    assert "weight_kg" not in df and "notes" not in df


def test_whoop_daily_columns():
    daily = pd.DataFrame(
        [{"day": "2026-11-27", "recovery_pct": 66.0, "rhr_bpm": 50.0, "hrv_rmssd_ms": 88.123}]
    )
    df = public.whoop_daily(daily, "A01")
    public.check_public(df, "whoop_daily.csv")
    assert df.loc[0, "hrv_rmssd_ms"] == 88.12 and pd.isna(df.loc[0, "strain"])
