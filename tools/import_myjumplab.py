#!/usr/bin/env python3
"""Import a My Jump Lab CSV export as historical CMJ sessions.

Jumps on the same local date form one session. Name and team columns are
dropped (pseudonymisation); heights and flight times are kept. By default the
result is written to data/private/ (git-ignored); --push uploads to Supabase.

    python tools/import_myjumplab.py export.csv --athlete A01 [--push]
"""

import argparse
import csv
import sys
import uuid
from collections import defaultdict
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "analysis"))

# Header names in the Chinese and English exports, mapped to fields.
COLUMNS = {
    "date": ("日期", "Date"),
    "height_cm": ("跳跃高度(cm)", "Jump height (cm)", "Height (cm)"),
    "flight_ms": ("腾空时间(ms)", "Flight time (ms)"),
    "ttt_ms": ("Time to takeoff (ms)",),
    "rsi_mod": ("RSI mod (m/s)",),
    "jump_type": ("跳跃类型", "Jump type"),
}
NAMESPACE = uuid.UUID("6f1c8f2e-4d39-4f8e-9a77-1d2b8f0c5a10")  # stable session ids across re-imports


def number(text: str):
    text = text.strip().replace(",", "")
    return None if text in ("", "---") else float(text)


def read(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig") as fh:
        rows = list(csv.reader(fh, delimiter=";"))
    header = [h.strip() for h in rows[0]]
    index = {}
    for field, names in COLUMNS.items():
        for name in names:
            if name in header:
                index[field] = header.index(name)
                break
    if "date" not in index or "height_cm" not in index or "flight_ms" not in index:
        raise SystemExit(f"unrecognised header: {header}")
    out = []
    for row in rows[1:]:
        if not row or not row[0].strip():
            continue
        if "jump_type" in index and row[index["jump_type"]].strip().upper() != "CMJ":
            continue
        day, clock = (x.strip() for x in row[index["date"]].split(","))
        ts = datetime.strptime(f"{day} {clock}", "%d.%m.%Y %H:%M")
        out.append(
            {
                "ts_local": ts,
                "height_cm": number(row[index["height_cm"]]),
                "flight_ms": number(row[index["flight_ms"]]),
                "ttt_ms": number(row[index["ttt_ms"]]) if "ttt_ms" in index else None,
                "rsi_mod": number(row[index["rsi_mod"]]) if "rsi_mod" in index else None,
            }
        )
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", type=Path)
    ap.add_argument("--athlete", required=True)
    ap.add_argument("--push", action="store_true")
    args = ap.parse_args()
    jumps = read(args.csv)
    sessions = defaultdict(list)
    for j in jumps:
        sessions[j["ts_local"].date()].append(j)
    out_dir = REPO / "data" / "private"
    out_dir.mkdir(parents=True, exist_ok=True)
    flat = out_dir / "myjumplab_jumps.csv"
    with flat.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["session", "date", "time", "idx", "height_cm", "flight_ms"])
        for day, js in sorted(sessions.items()):
            for k, j in enumerate(sorted(js, key=lambda x: x["ts_local"]), start=1):
                w.writerow(
                    [
                        day.isoformat(),
                        day.isoformat(),
                        j["ts_local"].strftime("%H:%M"),
                        k,
                        j["height_cm"],
                        j["flight_ms"],
                    ]
                )
    print(f"{len(jumps)} jumps in {len(sessions)} sessions -> {flat.relative_to(REPO)}")
    if not args.push:
        return 0

    from honestsignal.store import SupabaseRest
    from honestsignal.timeutil import london_to_utc

    db = SupabaseRest.from_env()
    if db is None:
        raise SystemExit("set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY (or SUPABASE_SECRET_KEY)")
    athlete = db.select("athletes", {"select": "id", "code": f"eq.{args.athlete}"})
    if athlete.empty:
        raise SystemExit(f"unknown athlete {args.athlete}")
    athlete_id = athlete["id"].iloc[0]
    for day, js in sorted(sessions.items()):
        js = sorted(js, key=lambda x: x["ts_local"])
        sid = str(uuid.uuid5(NAMESPACE, f"{args.athlete}:{day.isoformat()}"))
        first = js[0]["ts_local"]
        db.insert(
            "cmj_sessions",
            {
                "id": sid,
                "athlete_id": athlete_id,
                "source": "myjumplab_import",
                "time_source": "manual",
                # The export holds London wall-clock time; store UTC (BST is UTC+1).
                "started_at": london_to_utc(first).isoformat(),
                "context": "My Jump Lab history",
            },
            upsert_on="id",
        )
        db.insert(
            "cmj_jumps",
            [
                {
                    "session_id": sid,
                    "source": "video",
                    "idx": k,
                    "height_cm": j["height_cm"],
                    "flight_ms": j["flight_ms"],
                    "ttt_ms": j["ttt_ms"],
                    "rsi_mod": j["rsi_mod"],
                }
                for k, j in enumerate(js, start=1)
            ],
            upsert_on="session_id,source,idx",
        )
    print(f"pushed {len(sessions)} sessions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
