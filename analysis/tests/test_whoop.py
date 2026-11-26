import json

from honestsignal.whoop import daily_metrics, expected_signature, verify_signature

SECRET = "test-secret"
BODY = json.dumps(
    {
        "user_id": 10129,
        "id": "ecfc6a15-4661-442f-a9a4-f160dd7afae8",
        "type": "recovery.updated",
        "trace_id": "d3709ee7-104e-4f70-a928-2932964b017b",
    }
).encode()


def test_valid_signature_accepted():
    ts = "1795689600000"
    sig = expected_signature(BODY, ts, SECRET)
    assert verify_signature(BODY, ts, sig, SECRET, now_s=1795689600.5)


def test_tampered_body_or_old_timestamp_rejected():
    ts = "1795689600000"
    sig = expected_signature(BODY, ts, SECRET)
    assert not verify_signature(BODY + b" ", ts, sig, SECRET, now_s=1795689600.5)
    assert not verify_signature(BODY, ts, sig, SECRET, now_s=1795689600 + 3600)
    assert not verify_signature(BODY, "not-a-number", sig, SECRET)
    assert not verify_signature(BODY, ts, sig, "other-secret", now_s=1795689600.5)


def test_daily_metrics_attributes_to_wake_day():
    sleeps = [
        {
            "id": "s1",
            "start": "2026-11-23T23:10:00Z",
            "end": "2026-11-24T07:05:00Z",
            "nap": False,
            "score_state": "SCORED",
            "score": {
                "sleep_performance_percentage": 88,
                "stage_summary": {
                    "total_light_sleep_time_milli": 3.6e6 * 3.5,
                    "total_slow_wave_sleep_time_milli": 3.6e6 * 1.5,
                    "total_rem_sleep_time_milli": 3.6e6 * 2.0,
                },
            },
        },
    ]
    recoveries = [
        {
            "sleep_id": "s1",
            "score_state": "SCORED",
            "created_at": "2026-11-24T07:30:00Z",
            "score": {"recovery_score": 71, "resting_heart_rate": 48, "hrv_rmssd_milli": 92.5},
        }
    ]
    cycles = [
        {"start": "2026-11-24T07:05:00Z", "score_state": "SCORED", "score": {"strain": 12.4}},
        {"start": "2026-11-25T07:00:00Z", "score_state": "PENDING_SCORE", "score": None},
    ]
    df = daily_metrics(recoveries, sleeps, cycles)
    row = df.set_index("day").loc["2026-11-24"]
    assert row["recovery_pct"] == 71 and row["rhr_bpm"] == 48
    assert row["sleep_h"] == 7.0 and row["strain"] == 12.4
    assert "2026-11-25" not in set(df["day"])
