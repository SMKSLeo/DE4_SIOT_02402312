#!/usr/bin/env python3
"""Daily scheduled job (GitHub Actions, 09:30 London).

1. WHOOP reconciliation: webhooks can be missed or duplicated, so the last
   three days of recovery, sleep, cycles and workouts are pulled again and
   upserted (idempotent).
2. Keeps the free Supabase project active (it pauses after a week idle).

Environment: SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, WHOOP_CLIENT_ID, WHOOP_CLIENT_SECRET
"""

import datetime as dt
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "analysis"))

from honestsignal import whoop  # noqa: E402
from honestsignal.store import SupabaseRest  # noqa: E402

KINDS = {
    "recovery": "/v2/recovery",
    "sleep": "/v2/activity/sleep",
    "cycle": "/v2/cycle",
    "workout": "/v2/activity/workout",
}


def main() -> int:
    import os

    db = SupabaseRest.from_env()
    if db is None:
        print("SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY not set; nothing to do")
        return 0
    tokens = db.select("whoop_tokens", {"select": "*"})
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=3)).isoformat()
    for _, t in tokens.iterrows():
        access = t["access_token"]
        if dt.datetime.fromisoformat(t["expires_at"]) < dt.datetime.now(dt.timezone.utc) + dt.timedelta(
            minutes=5
        ):
            fresh = whoop.refresh_token(
                os.environ["WHOOP_CLIENT_ID"], os.environ["WHOOP_CLIENT_SECRET"], t["refresh_token"]
            )
            access = fresh["access_token"]
            db.insert(
                "whoop_tokens",
                {
                    "athlete_id": t["athlete_id"],
                    "whoop_user_id": int(t["whoop_user_id"]),
                    "access_token": access,
                    "refresh_token": fresh.get("refresh_token", t["refresh_token"]),
                    "expires_at": (
                        dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=fresh.get("expires_in", 3600))
                    ).isoformat(),
                },
                upsert_on="athlete_id",
            )
        for kind, path in KINDS.items():
            rows = []
            for rec in whoop.paginate(path, access, start=since):
                wid = rec.get("sleep_id") if kind == "recovery" else rec.get("id")
                rows.append(
                    {
                        "kind": kind,
                        "whoop_id": str(wid),
                        "athlete_id": t["athlete_id"],
                        "start_at": rec.get("start"),
                        "end_at": rec.get("end"),
                        "score_state": rec.get("score_state"),
                        "payload": rec,
                    }
                )
            if rows:
                db.insert("whoop_records", rows, upsert_on="kind,whoop_id")
            print(f"{kind}: {len(rows)} records")
    db.select("athletes", {"select": "id", "limit": "1"})  # keep-alive
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
