#!/usr/bin/env python3
"""Print a one-time WHOOP authorisation link for an athlete.

WHOOP requires a self-generated OAuth state to be exactly eight characters,
so the state cannot carry a signature. This tool stores a random 8-character
state in whoop_oauth_states together with the athlete it belongs to; the
whoop-oauth Edge Function accepts it once and only within 10 minutes, then
stores the tokens server-side.

Environment: SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY (or SUPABASE_SECRET_KEY), WHOOP_CLIENT_ID
    python tools/whoop_link.py A01
"""

import datetime as dt
import os
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "analysis"))

from honestsignal import whoop  # noqa: E402
from honestsignal.store import SupabaseRest  # noqa: E402


def main() -> int:
    if len(sys.argv) != 2 or not re.fullmatch(r"[A-Z]{1,3}[0-9]{2}", sys.argv[1]):
        print(__doc__)
        return 2
    code = sys.argv[1]
    db = SupabaseRest.from_env()
    client_id = os.environ.get("WHOOP_CLIENT_ID")
    if db is None or not client_id:
        raise SystemExit("set SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY and WHOOP_CLIENT_ID")
    athlete = db.select("athletes", {"select": "id", "code": f"eq.{code}"})
    if athlete.empty:
        raise SystemExit(f"unknown athlete {code}")
    state = whoop.new_state()
    expires = dt.datetime.now(dt.timezone.utc) + whoop.STATE_TTL
    db.insert(
        "whoop_oauth_states",
        {"state": state, "athlete_id": athlete["id"].iloc[0], "expires_at": expires.isoformat()},
    )
    redirect = db.url + "/functions/v1/whoop-oauth"
    link = whoop.authorize_url(client_id, redirect, state)
    print(f"Open within 10 minutes (single use), sign in to WHOOP and allow access:\n\n{link}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
