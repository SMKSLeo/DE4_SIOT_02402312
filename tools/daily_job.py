"""Daily scheduled job (GitHub Actions, 09:30 London), also run by hand to backfill.

1. WHOOP reconciliation: webhooks can be missed or duplicated, so the last
   three days of recovery, sleep, cycles and workouts are pulled again and
   upserted (idempotent). Cycles (day strain) have no webhook event, so this
   job is their only source.
2. Keeps the free Supabase project active (it pauses after a week idle).

Backfill once after connecting WHOOP, to load the history the webhook never saw:

    python tools/daily_job.py --days 60

Token refreshes go through honestsignal.whoop.ensure_fresh, which takes the
same refresh lease as the whoop-webhook Edge Function, so the two never
refresh at once (WHOOP rotates refresh tokens).

Environment: SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY (or SUPABASE_SECRET_KEY),
WHOOP_CLIENT_ID, WHOOP_CLIENT_SECRET
"""

import argparse
import datetime as dt
import os
import sys
from pathlib import Path

import requests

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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="WHOOP reconciliation / backfill and Supabase keep-alive")
    ap.add_argument("--days", type=int, default=3, help="how far back to pull (default 3)")
    args = ap.parse_args(argv)
    db = SupabaseRest.from_env()
    if db is None:
        print("SUPABASE_URL / SUPABASE_SECRET_KEY (or SUPABASE_SERVICE_ROLE_KEY) not set; nothing to do")
        return 0
    tokens = db.select("whoop_tokens", {"select": "*"})
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=args.days)).isoformat()

    def refresh(rt: str) -> dict:
        return whoop.refresh_token(os.environ["WHOOP_CLIENT_ID"], os.environ["WHOOP_CLIENT_SECRET"], rt)

    for _, t in tokens.iterrows():
        row = t.to_dict()
        for kind, path in KINDS.items():
            # Re-check before every collection: the webhook may refresh (and so
            # invalidate our access token) while this job runs. On a 401, re-read
            # the row once and retry with the token the other caller saved.
            for attempt in range(2):
                row = whoop.ensure_fresh(db, row, refresh)
                try:
                    records = list(whoop.paginate(path, row["access_token"], start=since))
                    break
                except requests.HTTPError as e:
                    if e.response is None or e.response.status_code != 401 or attempt == 1:
                        raise
                    flt = {"select": "*", "athlete_id": f"eq.{row['athlete_id']}"}
                    row = db.select("whoop_tokens", flt).iloc[0].to_dict()
            rows = []
            for rec in records:
                wid = rec.get("sleep_id") if kind == "recovery" else rec.get("id")
                rows.append(
                    {
                        "kind": kind,
                        "whoop_id": str(wid),
                        "athlete_id": row["athlete_id"],
                        "start_at": rec.get("start"),
                        "end_at": rec.get("end"),
                        "score_state": rec.get("score_state"),
                        "payload": rec,
                    }
                )
            if rows:
                db.insert("whoop_records", rows, upsert_on="kind,whoop_id")
            print(f"{kind}: {len(rows)} records since {since[:10]}")
    db.select("athletes", {"select": "id", "limit": "1"})  # keep-alive
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
