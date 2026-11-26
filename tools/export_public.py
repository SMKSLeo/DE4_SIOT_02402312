"""Write the de-identified, publishable data set to data/public/.

    python tools/export_public.py --myjumplab data/private/myjumplab_clean.csv   # all files
    python tools/export_public.py --only checkins.csv                            # one file

Every table is rebuilt from an allowlist (honestsignal.public) and checked
before it is written: pseudonymous code, dates only, no free text, no weight,
no tokens. A MANIFEST.json records row counts and SHA-256 hashes, so the
report can cite exactly which version of the data it was computed from.

Writing a file is not publishing it: review the files, then commit only the
ones you have decided to share (data/public/DATASHEET.md, "Distribution").

Environment for the database tables: SUPABASE_URL and SUPABASE_SECRET_KEY
(or SUPABASE_SERVICE_ROLE_KEY).
"""

import argparse
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "analysis"))

from honestsignal import myjumplab as mjl  # noqa: E402
from honestsignal import public  # noqa: E402

OUT = REPO / "data" / "public"
JUMP_COLUMNS = "session_id,source,idx,flight_ms,height_cm,ttt_ms,propulsion_peak_g,landing_peak_g,flags"


def manifest(folder: Path) -> dict:
    files = {}
    for path in sorted(folder.glob("*.csv")):
        data = path.read_bytes()
        files[path.name] = {"rows": max(data.count(b"\n") - 1, 0), "sha256": hashlib.sha256(data).hexdigest()}
    return {"generated": dt.date.today().isoformat(), "files": files}


def from_database(only: set[str] | None) -> list[Path]:
    from honestsignal import whoop
    from honestsignal.store import SupabaseRest

    db = SupabaseRest.from_env()
    if db is None:
        raise SystemExit("set SUPABASE_URL and SUPABASE_SECRET_KEY (or SUPABASE_SERVICE_ROLE_KEY)")
    athletes = db.select("athletes", {"select": "id,code"})
    codes = dict(zip(athletes["id"], athletes["code"], strict=True))
    want = lambda name: only is None or name in only  # noqa: E731
    written = []

    if want("cmj_sessions.csv") or want("cmj_jumps.csv"):
        sessions = db.select(
            "cmj_sessions",
            {
                "select": "id,athlete_id,source,started_at,received_at,seq,duration_s,odr_measured_hz,"
                "fifo_overflows,calibration_sd_g,battery_pct_start,battery_pct_end",
                "source": "neq.myjumplab_import",  # the history has its own file
            },
        )
        jumps = db.select(
            "cmj_jumps",
            {"select": JUMP_COLUMNS},
        )
        if not sessions.empty:
            s, j = public.cmj_tables(sessions, jumps, codes)
            written += [
                public.write_public(s, "cmj_sessions.csv", OUT),
                public.write_public(j, "cmj_jumps.csv", OUT),
            ]
    if want("checkins.csv"):
        df = db.select(
            "checkins",
            {"select": "athlete_id,day,sleep,stress,fatigue,soreness,sharpness,rhr_bpm,rhr_source"},
        )
        if not df.empty:
            written.append(public.write_public(public.checkins(df, codes), "checkins.csv", OUT))
    if want("training.csv"):
        df = db.select(
            "training_sessions", {"select": "athlete_id,day,kind,intent,duration_min,srpe,load_au"}
        )
        if not df.empty:
            written.append(public.write_public(public.training(df, codes), "training.csv", OUT))
    if want("whoop_daily.csv"):
        raw = db.select("whoop_records", {"select": "kind,athlete_id,payload"})
        if not raw.empty:
            frames = []
            for athlete_id, g in raw.groupby("athlete_id"):
                by = {
                    k: [p for p in g.loc[g["kind"] == k, "payload"]] for k in ("recovery", "sleep", "cycle")
                }
                daily = whoop.daily_metrics(by["recovery"], by["sleep"], by["cycle"])
                if not daily.empty:
                    frames.append(public.whoop_daily(daily, codes[athlete_id]))
            if frames:
                import pandas as pd

                written.append(
                    public.write_public(pd.concat(frames, ignore_index=True), "whoop_daily.csv", OUT)
                )
    if want("coach_decisions.csv"):
        df = db.select("coach_decisions", {"select": "athlete_id,day,decision"})
        if not df.empty:
            written.append(public.write_public(public.coach_decisions(df, codes), "coach_decisions.csv", OUT))
    return written


def shown(p: Path) -> str:
    return str(p.relative_to(REPO)) if p.is_relative_to(REPO) else str(p)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument(
        "--myjumplab", type=Path, help="cleaned My Jump Lab file (data/private/myjumplab_clean.csv)"
    )
    ap.add_argument("--only", action="append", help="write only this file (repeatable)")
    args = ap.parse_args(argv)
    only = set(args.only) if args.only else None
    written = []
    if args.myjumplab:
        rows = mjl.read_clean(args.myjumplab)
        written.append(public.write_public(public.myjumplab_history(rows), "cmj_myjumplab_history.csv", OUT))
    if only is None or only - {"cmj_myjumplab_history.csv"}:
        written += from_database(only)
    (OUT / "MANIFEST.json").write_text(json.dumps(manifest(OUT), indent=2) + "\n", encoding="utf-8")
    for p in written:
        print(f"wrote {shown(p)}")
    print("review the files before committing them; see data/public/DATASHEET.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
