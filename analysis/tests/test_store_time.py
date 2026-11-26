import datetime as dt

from honestsignal.store import SupabaseRest
from honestsignal.timeutil import london_to_utc

UTC = dt.timezone.utc


def test_legacy_jwt_key_sent_as_apikey_and_bearer():
    h = SupabaseRest("https://x.supabase.co", "eyJhbGciOiJIUzI1NiJ9.e30.sig")._headers()
    assert h["apikey"].startswith("eyJ") and h["Authorization"].startswith("Bearer eyJ")


def test_new_secret_key_sent_as_apikey_only():
    h = SupabaseRest("https://x.supabase.co", "sb_secret_abc123")._headers()
    assert h["apikey"] == "sb_secret_abc123" and "Authorization" not in h


def test_from_env_prefers_new_secret_key(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://x.supabase.co/")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "eyJlegacy")
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "sb_secret_new")
    db = SupabaseRest.from_env()
    assert db.url == "https://x.supabase.co" and db.key == "sb_secret_new"


def test_london_summer_time_is_utc_plus_one():
    # 15 Oct 2026 18:05 BST -> 17:05 UTC
    assert london_to_utc(dt.datetime(2026, 10, 15, 18, 5)) == dt.datetime(2026, 10, 15, 17, 5, tzinfo=UTC)


def test_london_winter_time_is_utc():
    assert london_to_utc(dt.datetime(2026, 11, 27, 18, 5)) == dt.datetime(2026, 11, 27, 18, 5, tzinfo=UTC)


def test_clock_change_day_2026():
    # Clocks went back at 02:00 BST on 25 Oct 2026; 01:30 is ambiguous -> first (BST) occurrence.
    assert london_to_utc(dt.datetime(2026, 10, 25, 1, 30)).hour == 0
    assert london_to_utc(dt.datetime(2026, 10, 25, 12, 0)).hour == 12
