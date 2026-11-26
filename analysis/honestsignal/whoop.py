"""WHOOP integration: webhook signature check and API (v2) mapping.

Webhooks only say *that* something changed; the data is fetched from the API
(https://api.prod.whoop.com/developer/v2/...). Deliveries can be duplicated
or missed, so events are de-duplicated by trace_id and a daily job pulls the
last few days again (reconciliation).

Signature (developer.whoop.com/docs/developing/webhooks):
    base64( HMAC-SHA256( client_secret, X-WHOOP-Signature-Timestamp + raw_body ) )
The timestamp is in milliseconds since the Unix epoch.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
from collections.abc import Iterator

import pandas as pd
import requests

API = "https://api.prod.whoop.com/developer"
TOKEN_URL = "https://api.prod.whoop.com/oauth/oauth2/token"


def expected_signature(raw_body: bytes, timestamp_ms: str, secret: str) -> str:
    mac = hmac.new(secret.encode(), timestamp_ms.encode() + raw_body, hashlib.sha256)
    return base64.b64encode(mac.digest()).decode()


def verify_signature(
    raw_body: bytes,
    timestamp_ms: str,
    signature: str,
    secret: str,
    tolerance_s: float = 300.0,
    now_s: float | None = None,
) -> bool:
    """True when the signature matches and the timestamp is recent (replay guard)."""
    try:
        ts = int(timestamp_ms) / 1000.0
    except (TypeError, ValueError):
        return False
    now_s = time.time() if now_s is None else now_s
    if abs(now_s - ts) > tolerance_s:
        return False
    return hmac.compare_digest(expected_signature(raw_body, timestamp_ms, secret), signature or "")


def refresh_token(client_id: str, client_secret: str, refresh: str) -> dict:
    """Exchange a refresh token (requires the 'offline' scope) for new tokens."""
    r = requests.post(
        TOKEN_URL,
        data={
            "grant_type": "refresh_token",
            "refresh_token": refresh,
            "client_id": client_id,
            "client_secret": client_secret,
            "scope": "offline",
        },
        timeout=20,
    )
    r.raise_for_status()
    return r.json()


def paginate(
    path: str, access_token: str, start: str | None = None, end: str | None = None
) -> Iterator[dict]:
    """Yield records from a v2 collection endpoint (limit 25 per page)."""
    params: dict[str, str | int] = {"limit": 25}
    if start:
        params["start"] = start
    if end:
        params["end"] = end
    headers = {"Authorization": f"Bearer {access_token}"}
    while True:
        r = requests.get(f"{API}{path}", headers=headers, params=params, timeout=20)
        r.raise_for_status()
        body = r.json()
        yield from body.get("records", [])
        token = body.get("next_token")
        if not token:
            return
        params["nextToken"] = token


def daily_metrics(recoveries: list[dict], sleeps: list[dict], cycles: list[dict]) -> pd.DataFrame:
    """One row per day from v2 records.

    Recovery and sleep are attributed to the day the sleep ended (the morning
    they describe); strain to the cycle's start day. Unscored records
    (score_state != "SCORED") are skipped.
    """
    rows: dict[str, dict] = {}

    def day_of(ts: str | None) -> str | None:
        return pd.Timestamp(ts).tz_convert("Europe/London").date().isoformat() if ts else None

    sleep_end = {s.get("id"): s.get("end") for s in sleeps}
    for rec in recoveries:
        if rec.get("score_state") != "SCORED":
            continue
        day = day_of(sleep_end.get(rec.get("sleep_id")) or rec.get("created_at"))
        s = rec.get("score") or {}
        rows.setdefault(day, {}).update(
            recovery_pct=s.get("recovery_score"),
            rhr_bpm=s.get("resting_heart_rate"),
            hrv_rmssd_ms=s.get("hrv_rmssd_milli"),
        )
    for sl in sleeps:
        if sl.get("score_state") != "SCORED" or sl.get("nap"):
            continue
        s = sl.get("score") or {}
        st = s.get("stage_summary") or {}
        asleep = sum(
            st.get(k, 0) or 0
            for k in (
                "total_light_sleep_time_milli",
                "total_slow_wave_sleep_time_milli",
                "total_rem_sleep_time_milli",
            )
        )
        rows.setdefault(day_of(sl.get("end")), {}).update(
            sleep_h=asleep / 3.6e6 if asleep else None,
            sleep_performance_pct=s.get("sleep_performance_percentage"),
        )
    for cy in cycles:
        if cy.get("score_state") != "SCORED":
            continue
        s = cy.get("score") or {}
        rows.setdefault(day_of(cy.get("start")), {}).update(strain=s.get("strain"))
    df = pd.DataFrame.from_dict(rows, orient="index")
    df.index.name = "day"
    return df.sort_index().reset_index()
