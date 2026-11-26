"""Clean and import My Jump Lab history as CMJ sessions (source: video).

Input is either the app's raw CSV export or a cleaned file made by this tool
(honestsignal.myjumplab). A raw export is cleaned first: local times are read
in Europe/London unless a date falls in an --away period, every jump is
checked, and the cleaned file is written to data/private/ (git-ignored).
--push then uploads it; re-imports overwrite (stable session ids).

    python tools/import_myjumplab.py export.csv --athlete A01 \\
        --away 2026-08-29..2026-09-23=Asia/Shanghai \\
        --away-assumed 2026-09-24..2026-09-27=Asia/Shanghai
    python tools/import_myjumplab.py data/private/myjumplab_clean.csv --athlete A01 --push

Jumps marked include=0 (suspected frame-labelling errors) are uploaded with
the "voided" flag (512), so they stay in the database but out of every mean.
"""

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "analysis"))

from honestsignal import myjumplab as mjl  # noqa: E402

VOIDED = 1 << 9


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", type=Path)
    ap.add_argument("--athlete", required=True)
    ap.add_argument("--away", action="append", default=[], help="START..END=Zone, place confirmed")
    ap.add_argument("--away-assumed", action="append", default=[], help="START..END=Zone, place assumed")
    ap.add_argument("--out", type=Path, default=REPO / "data" / "private" / "myjumplab_clean.csv")
    ap.add_argument("--push", action="store_true")
    args = ap.parse_args(argv)

    if mjl.is_clean_file(args.csv):
        rows = mjl.read_clean(args.csv)
        print(f"read cleaned file {args.csv}")
    else:
        periods = [mjl.Period.parse(p) for p in args.away]
        periods += [mjl.Period.parse(p, basis="assumed") for p in args.away_assumed]
        rows = mjl.clean(mjl.parse_export(args.csv), args.athlete, periods)
        mjl.write_clean(rows, args.out)
        rows = mjl.read_clean(args.out)
        print(f"cleaned -> {args.out}")
    s = mjl.summary(rows)
    print(
        f"{s['jumps']} jumps in {s['sessions']} sessions, {s['first']} to {s['last']}; "
        f"{s['flagged']} flagged, {s['excluded']} excluded from means"
    )
    for r in rows:
        if r["flags"]:
            print(f"  {r['ts_local']} {r['height_cm']} cm: {r['flags']} ({r['note']})")
    if not args.push:
        return 0

    from honestsignal.store import SupabaseRest

    db = SupabaseRest.from_env()
    if db is None:
        raise SystemExit("set SUPABASE_URL and SUPABASE_SECRET_KEY (or SUPABASE_SERVICE_ROLE_KEY)")
    athlete = db.select("athletes", {"select": "id", "code": f"eq.{args.athlete}"})
    if athlete.empty:
        raise SystemExit(f"unknown athlete {args.athlete}")
    athlete_id = athlete["id"].iloc[0]
    by_session: dict[str, list[dict]] = {}
    for r in rows:
        by_session.setdefault(r["session_id"], []).append(r)
    for sid, js in by_session.items():
        js.sort(key=lambda r: r["idx"])
        db.insert(
            "cmj_sessions",
            {
                "id": sid,
                "athlete_id": athlete_id,
                "source": "myjumplab_import",
                "time_source": "manual",
                "started_at": js[0]["ts_utc"],
                "context": f"My Jump Lab history ({js[0]['tz']}, {js[0]['tz_basis']})",
            },
            upsert_on="id",
        )
        db.insert(
            "cmj_jumps",
            [
                {
                    "session_id": sid,
                    "source": "video",
                    "idx": r["idx"],
                    "height_cm": r["height_cm"],
                    "flight_ms": r["flight_ms"],
                    "ttt_ms": r["ttt_ms"],
                    "rsi_mod": r["rsi_mod"],
                    "flags": 0 if r["include"] else VOIDED,
                }
                for r in js
            ],
            upsert_on="session_id,source,idx",
        )
    print(f"pushed {len(by_session)} sessions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
