"""Attach a day's My Jump Lab video labels to the node set of that day (validation).

    python tools/attach_video.py export.csv --date 2026-11-27              # show the pairing only
    python tools/attach_video.py export.csv --date 2026-11-27 --push       # store it
    python tools/attach_video.py export.csv --date 2026-11-27 --skip-video 3

The export may be the app's raw CSV or a cleaned file (honestsignal.myjumplab).
The day's countermovement jumps are taken in the order they were labelled, so
label them in the order they were jumped, on the day of the test.

The node set of the same London date is read from Supabase and the two lists
are paired by flight time with an order-preserving alignment
(honestsignal.pairing), which copes with a jump the node missed or a false
trigger. The pairing is printed first; check it against what you saw at the
gym (which jump made no beep), force a known miss out with --skip-video N, and
add --push when it is right.

--push replaces the set's video labels. Each video jump is stored under the
node's session with source 'video', using the matched node jump's idx; a jump
the node missed is stored as idx 100 + its position, so the jump_pairs view
shows it with no node value and it counts against the detection rate.

From the first validation day on, use this tool for new exports and do not
re-run tools/import_myjumplab.py --push on them: that tool imports history as
separate video sessions, and the same jumps would then be stored twice.

Environment: SUPABASE_URL and SUPABASE_SECRET_KEY (or SUPABASE_SERVICE_ROLE_KEY)
"""

import argparse
import datetime as dt
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "analysis"))

from honestsignal import myjumplab as mjl  # noqa: E402
from honestsignal import pairing  # noqa: E402

LONDON = ZoneInfo("Europe/London")
VOIDED = 1 << 9


def video_labels(path: Path, athlete: str, day: dt.date) -> list[dict]:
    rows = mjl.read_clean(path) if mjl.is_clean_file(path) else mjl.clean(mjl.parse_export(path), athlete)
    rows = [r for r in rows if r["session_date_local"] == day.isoformat()]
    return sorted(rows, key=lambda r: r["idx"])


def london_day(started_at: object, received_at: object) -> dt.date | None:
    """London date of a set: its start time, or when the server received it if the node had no clock."""
    for ts in (started_at, received_at):
        if isinstance(ts, str) and ts:
            return dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(LONDON).date()
    return None


def fmt(x: float | None, spec: str = ".1f") -> str:
    return "-" if x is None else format(x, spec)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", type=Path)
    ap.add_argument("--date", required=True, type=dt.date.fromisoformat, help="test day, YYYY-MM-DD (London)")
    ap.add_argument("--athlete", default="A01")
    ap.add_argument("--session", help="first characters of the node session id, if the day has several sets")
    ap.add_argument("--skip-video", type=int, action="append", default=[], help="video jump the node missed")
    ap.add_argument("--push", action="store_true", help="store the pairing (replaces earlier video labels)")
    args = ap.parse_args(argv)

    labels = video_labels(args.csv, args.athlete, args.date)
    if not labels:
        raise SystemExit(f"no countermovement jumps dated {args.date} in {args.csv}")

    from honestsignal.store import SupabaseRest

    db = SupabaseRest.from_env()
    if db is None:
        raise SystemExit("set SUPABASE_URL and SUPABASE_SECRET_KEY (or SUPABASE_SERVICE_ROLE_KEY)")
    athlete = db.select("athletes", {"select": "id", "code": f"eq.{args.athlete}"})
    if athlete.empty:
        raise SystemExit(f"unknown athlete {args.athlete}")
    athlete_id = athlete["id"].iloc[0]
    sessions = db.select(
        "cmj_sessions",
        {
            "select": "id,source,started_at,received_at,seq",
            "athlete_id": f"eq.{athlete_id}",
            "order": "received_at",
        },
    )
    if sessions.empty:
        raise SystemExit("no CMJ sessions in the database yet")
    sessions["day"] = [
        london_day(a, b) for a, b in zip(sessions["started_at"], sessions["received_at"], strict=True)
    ]
    today = sessions[sessions["day"] == args.date]
    if (today["source"] == "myjumplab_import").any():
        print("note: this day also has an imported My Jump Lab session; its jumps are not used here")
    node_sets = sessions[sessions["source"] == "node"]
    if args.session:  # explicit choice, e.g. a set whose clock was not set
        node_sets = node_sets[node_sets["id"].str.startswith(args.session)]
    else:
        node_sets = node_sets[node_sets["day"] == args.date]
    if len(node_sets) != 1:
        print("node sets:" if len(node_sets) else f"no node set on {args.date}. Recent node sets:")
        listed = node_sets if len(node_sets) else sessions[sessions["source"] == "node"].tail(5)
        for _, s in listed.iterrows():
            print(f"  {s['id']}  day {s['day']}  started {s['started_at']}  seq {s['seq']}")
        raise SystemExit("choose one with --session <first characters of its id>")
    session_id = node_sets["id"].iloc[0]

    node = db.select(
        "cmj_jumps",
        {
            "select": "idx,flight_ms,height_cm,flags",
            "session_id": f"eq.{session_id}",
            "source": "eq.node",
            "order": "idx",
        },
    )
    node_list = [(int(r.idx), float(r.flight_ms)) for r in node.itertuples()] if not node.empty else []
    node_info = {int(r.idx): r for r in node.itertuples()} if not node.empty else {}
    pairs, offset = pairing.align(
        [r["flight_ms"] for r in labels], node_list, skip_video=set(args.skip_video)
    )

    print(
        f"node set {session_id[:8]} on {args.date}: {len(labels)} video labels, {len(node_list)} node jumps"
    )
    print(f"typical node - video flight offset: {offset:+.1f} ms\n")
    print(" video  flight_ms  height_cm |  node  flight_ms  height_cm  flags | node-video ms")
    for p in pairs:
        v = labels[p.video - 1] if p.video else None
        n = node_info.get(p.node) if p.node is not None else None
        note = "missed by node" if n is None else ("extra node trigger" if v is None else f"{p.diff_ms:+.1f}")
        print(
            f" {p.video or '-':>5}  {fmt(v and v['flight_ms']):>9}  {fmt(v and v['height_cm'], '.2f'):>9} |"
            f" {p.node if p.node is not None else '-':>5}  {fmt(n and n.flight_ms):>9}"
            f"  {fmt(n and n.height_cm, '.2f'):>9}  {int(n.flags) if n is not None else '-':>5} | {note}"
        )
    residuals = [p.diff_ms - offset for p in pairs if p.diff_ms is not None]
    if residuals and max(abs(r) for r in residuals) > pairing.GAP_MS:
        print("\nwarning: a pair differs from the others by more than the gap cost; check the order")

    if not args.push:
        print("\nnothing stored; add --push when the pairing is right")
        return 0
    rows = []
    for p in pairs:
        if p.video is None:
            continue
        v = labels[p.video - 1]
        rows.append(
            {
                "session_id": session_id,
                "source": "video",
                "idx": pairing.video_idx(p),
                "flight_ms": v["flight_ms"],
                "height_cm": v["height_cm"],
                "ttt_ms": v.get("ttt_ms"),
                "rsi_mod": v.get("rsi_mod"),
                "flags": 0 if v["include"] else VOIDED,
            }
        )
    db.delete("cmj_jumps", {"session_id": f"eq.{session_id}", "source": "eq.video"})
    db.insert("cmj_jumps", rows, upsert_on="session_id,source,idx")
    print(f"\nstored {len(rows)} video labels under node set {session_id[:8]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
