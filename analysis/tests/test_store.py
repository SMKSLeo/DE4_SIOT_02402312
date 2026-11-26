from honestsignal.store import SupabaseRest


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
