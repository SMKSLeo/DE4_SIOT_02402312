import datetime as dt
import json
import re
from urllib.parse import parse_qs, urlparse

import pandas as pd
import pytest
from honestsignal import whoop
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


# --- OAuth state and serialised token refresh -------------------------------

T0 = dt.datetime(2026, 11, 27, 9, 30, tzinfo=dt.timezone.utc)


def test_state_is_eight_alphanumerics_and_random():
    states = {whoop.new_state() for _ in range(200)}
    assert all(re.fullmatch(r"[A-Za-z0-9]{8}", s) for s in states)
    assert len(states) == 200


def test_authorize_url_carries_state_scopes_and_redirect():
    url = whoop.authorize_url("cid", "https://x.supabase.co/functions/v1/whoop-oauth", "Ab3dE5gH")
    q = parse_qs(urlparse(url).query)
    assert q["state"] == ["Ab3dE5gH"]
    assert q["redirect_uri"] == ["https://x.supabase.co/functions/v1/whoop-oauth"]
    assert "offline" in q["scope"][0].split() and "read:body_measurement" not in q["scope"][0]


class FakeDb:
    """whoop_tokens + claim_whoop_refresh in memory, with WHOOP's token rotation."""

    def __init__(self, expires_in: dt.timedelta):
        self.clock = T0
        self.row = {
            "athlete_id": "a1",
            "whoop_user_id": 42,
            "access_token": "access-0",
            "refresh_token": "refresh-0",
            "expires_at": (T0 + expires_in).isoformat(),
            "refresh_lock_until": None,
        }
        self.locked_until = None
        self.log: list[str] = []

    def select(self, table, params):
        return pd.DataFrame([dict(self.row)])

    def update(self, table, filters, fields):
        self.row.update(fields)
        if "refresh_lock_until" in fields and fields["refresh_lock_until"] is None:
            self.locked_until = None
        return [self.row]

    def rpc(self, fn, args):
        assert fn == "claim_whoop_refresh"
        if self.locked_until and self.locked_until > self.clock:
            return False
        self.locked_until = self.clock + dt.timedelta(seconds=args["p_lease_s"])
        self.log.append("claim")
        return True

    def refresh(self, rt):
        if rt != self.row["refresh_token"]:
            raise RuntimeError("invalid_grant: refresh token already rotated")
        gen = int(rt.split("-")[1]) + 1
        self.log.append(f"refresh {rt}")
        return {"access_token": f"access-{gen}", "refresh_token": f"refresh-{gen}", "expires_in": 3600}

    def refreshed_elsewhere(self):
        self.row.update(
            access_token="access-1",
            refresh_token="refresh-1",
            expires_at=(self.clock + dt.timedelta(hours=1)).isoformat(),
        )
        self.locked_until = None


def run(db: FakeDb, row: dict, sleep=None):
    def tick(s):
        db.clock += dt.timedelta(seconds=s)
        if sleep:
            sleep()

    return whoop.ensure_fresh(db, row, db.refresh, sleep=tick, now=lambda: db.clock)


def test_fresh_token_is_not_refreshed():
    db = FakeDb(dt.timedelta(hours=1))
    assert run(db, dict(db.row))["access_token"] == "access-0"
    assert db.log == []


def test_expiring_token_refreshed_once_and_rotation_saved():
    db = FakeDb(dt.timedelta(minutes=1))
    out = run(db, dict(db.row))
    assert out["access_token"] == "access-1"
    assert db.row["refresh_token"] == "refresh-1" and db.locked_until is None
    assert db.log == ["claim", "refresh refresh-0"]


def test_loser_of_the_lease_waits_and_does_not_refresh():
    db = FakeDb(dt.timedelta(minutes=1))
    stale = dict(db.row)
    db.locked_until = db.clock + dt.timedelta(seconds=30)  # the webhook is refreshing
    out = run(db, stale, sleep=db.refreshed_elsewhere)
    assert out["access_token"] == "access-1"
    assert not any(entry.startswith("refresh") for entry in db.log)


def test_claim_after_someone_else_refreshed_does_not_refresh_again():
    db = FakeDb(dt.timedelta(minutes=1))
    stale = dict(db.row)
    db.refreshed_elsewhere()
    assert run(db, stale)["access_token"] == "access-1"
    assert db.log == ["claim"] and db.locked_until is None


def test_failed_refresh_releases_the_lease():
    db = FakeDb(dt.timedelta(minutes=1))

    def boom(rt):
        raise RuntimeError("500")

    db.refresh = boom
    with pytest.raises(RuntimeError):
        run(db, dict(db.row))
    assert db.locked_until is None
