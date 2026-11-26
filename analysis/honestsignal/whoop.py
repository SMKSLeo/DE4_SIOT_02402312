"""WHOOP integration: webhook signature check and API (v2) mapping.

Webhooks only say *that* something changed; the data is fetched from the API
(https://api.prod.whoop.com/developer/v2/...). Deliveries can be duplicated
or missed, so events are de-duplicated by trace_id and a daily job pulls the
last few days again (reconciliation).

Signature (developer.whoop.com/docs/developing/webhooks):
    base64( HMAC-SHA256( client_secret, X-WHOOP-Signature-Timestamp + raw_body ) )
The timestamp is in milliseconds since the Unix epoch.

OAuth (developer.whoop.com/docs/developing/oauth): a self-generated state must
be exactly eight characters, and every refresh rotates the refresh token and
invalidates the old access token. States are therefore stored server-side
(whoop_oauth_states), and refreshes are serialised with a lease on the token
row (claim_whoop_refresh), shared with the whoop-webhook Edge Function.
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import secrets
import string
import time
from collections.abc import Callable, Iterator
from urllib.parse import urlencode

import pandas as pd
import requests

API = "https://api.prod.whoop.com/developer"
TOKEN_URL = "https://api.prod.whoop.com/oauth/oauth2/token"
AUTH_URL = "https://api.prod.whoop.com/oauth/oauth2/auth"
SCOPES = "offline read:recovery read:sleep read:cycles read:workout read:profile"

STATE_ALPHABET = string.ascii_letters + string.digits
STATE_TTL = dt.timedelta(minutes=10)
REFRESH_MARGIN = dt.timedelta(minutes=5)
LEASE_S = 30


def new_state() -> str:
    """Random 8-character OAuth state (62^8 ≈ 2·10^14 values; single use, 10-minute life)."""
    return "".join(secrets.choice(STATE_ALPHABET) for _ in range(8))


def authorize_url(client_id: str, redirect_uri: str, state: str) -> str:
    return f"{AUTH_URL}?" + urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": SCOPES,
            "state": state,
        }
    )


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
    """Exchange a refresh token (requires the 'offline' scope) for new tokens.

    Call it through ensure_fresh: WHOOP rotates the refresh token, so two
    callers refreshing at once leave one of them with invalid tokens.
    """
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


def _expires(row: dict) -> dt.datetime:
    return dt.datetime.fromisoformat(str(row["expires_at"]).replace("Z", "+00:00"))


def is_fresh(row: dict, now: dt.datetime) -> bool:
    return _expires(row) - now > REFRESH_MARGIN


def ensure_fresh(
    db,
    row: dict,
    refresh: Callable[[str], dict],
    *,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.timezone.utc),
    wait_s: float = 1.0,
    tries: int = 20,
) -> dict:
    """Return a usable token row; only the holder of the refresh lease refreshes.

    `db` needs select/update/rpc as in SupabaseRest; `refresh(refresh_token)`
    returns WHOOP's token response. Mirrors ensureFresh in
    server/supabase/functions/_shared/whoop.ts.
    """
    athlete = row["athlete_id"]
    flt = {"athlete_id": f"eq.{athlete}"}

    def read() -> dict:
        df = db.select("whoop_tokens", {"select": "*", **flt})
        return df.iloc[0].to_dict() if len(df) else row

    if is_fresh(row, now()):
        return row
    for _ in range(tries):
        if db.rpc("claim_whoop_refresh", {"p_athlete": athlete, "p_lease_s": LEASE_S}) is True:
            try:
                current = read()
                if is_fresh(current, now()):
                    db.update("whoop_tokens", flt, {"refresh_lock_until": None})
                    return current
                t = refresh(current["refresh_token"])
                fields = {
                    "access_token": t["access_token"],
                    "refresh_token": t.get("refresh_token") or current["refresh_token"],
                    "expires_at": (now() + dt.timedelta(seconds=t.get("expires_in", 3600))).isoformat(),
                    "refresh_lock_until": None,
                    "updated_at": now().isoformat(),
                }
                db.update("whoop_tokens", flt, fields)
                return {**current, **fields}
            except Exception:
                db.update("whoop_tokens", flt, {"refresh_lock_until": None})
                raise
        sleep(wait_s)
        current = read()
        if is_fresh(current, now()):
            return current
    raise TimeoutError("timed out waiting for another WHOOP token refresh")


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
