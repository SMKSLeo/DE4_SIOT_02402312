"""My Jump Lab history: parse the app's CSV export, clean it, read the cleaned file.

My Jump Lab measures flight time from 240 fps video (take-off and landing
frames chosen by hand) and derives height as h = g t^2 / 8. Its export holds
wall-clock time in whatever time zone the phone was in, with no zone, so the
athlete's location has to be supplied: by default London, with "away"
periods (for example a stay in China) in their own zone.

Cleaning keeps every jump and adds what an analysis needs to trust it:

- ts_utc from the local time and the zone of the place, and whether that place
  is confirmed or assumed;
- session date (local) and jump order within the session;
- height recomputed from flight time; a jump whose stated height disagrees
  with its own flight time is flagged;
- a within-session outlier check: a jump more than OUTLIER_TE_MULTIPLE times the
  typical error from its session median (sessions of 3 or more jumps) is
  flagged as a suspected frame-labelling error and excluded from means, but
  kept in the file.

The cleaned CSV is the input of tools/import_myjumplab.py. Personal data:
it lives in data/private/ (git-ignored), never in the repository.
"""

from __future__ import annotations

import csv
import datetime as dt
import statistics
import uuid
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

from .constants import TE_WITHIN_SESSION_CM, VIDEO_FPS, G

NAMESPACE = uuid.UUID("6f1c8f2e-4d39-4f8e-9a77-1d2b8f0c5a10")  # stable session ids across re-imports
HOME_TZ = "Europe/London"
OUTLIER_TE_MULTIPLE = 3.0
HEIGHT_TOLERANCE_CM = 0.05

# Header names in the Chinese and English exports, mapped to fields.
COLUMNS = {
    "date": ("日期", "Date"),
    "height_cm": ("跳跃高度(cm)", "Jump height (cm)", "Height (cm)"),
    "flight_ms": ("腾空时间(ms)", "Flight time (ms)"),
    "ttt_ms": ("Time to takeoff (ms)",),
    "rsi_mod": ("RSI mod (m/s)",),
    "jump_type": ("跳跃类型", "Jump type"),
    "colour": ("颜色", "Color", "Colour"),
}

CLEAN_FIELDS = [
    "athlete",
    "session_date_local",
    "session_id",
    "idx",
    "ts_local",
    "tz",
    "tz_basis",
    "ts_utc",
    "flight_ms",
    "height_cm",
    "height_from_flight_cm",
    "ttt_ms",
    "rsi_mod",
    "include",
    "flags",
    "note",
    "mjl_colour",
]


@dataclass(frozen=True)
class Period:
    """Dates (inclusive, local) spent in another time zone."""

    start: dt.date
    end: dt.date
    tz: str
    basis: str = "confirmed"

    @classmethod
    def parse(cls, text: str, basis: str = "confirmed") -> Period:
        """'2026-08-29..2026-09-27=Asia/Shanghai'"""
        span, tz = text.split("=")
        a, b = span.split("..")
        ZoneInfo(tz)  # validate
        return cls(dt.date.fromisoformat(a), dt.date.fromisoformat(b), tz, basis)


def _number(text: str) -> float | None:
    text = (text or "").strip().replace(",", "")
    return None if text in ("", "---") else float(text)


def parse_export(path: Path) -> list[dict]:
    """Rows of a My Jump Lab CSV export (CMJ only), with naive local timestamps.

    Name and team columns are not read (pseudonymisation).
    """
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
        raise ValueError(f"unrecognised My Jump Lab header: {header}")
    out = []
    for row in rows[1:]:
        if not row or not row[0].strip():
            continue
        if "jump_type" in index and row[index["jump_type"]].strip().upper() != "CMJ":
            continue
        day, clock = (x.strip() for x in row[index["date"]].split(","))
        out.append(
            {
                "ts_local": dt.datetime.strptime(f"{day} {clock}", "%d.%m.%Y %H:%M"),
                "height_cm": _number(row[index["height_cm"]]),
                "flight_ms": _number(row[index["flight_ms"]]),
                "ttt_ms": _number(row[index["ttt_ms"]]) if "ttt_ms" in index else None,
                "rsi_mod": _number(row[index["rsi_mod"]]) if "rsi_mod" in index else None,
                "mjl_colour": row[index["colour"]].strip() if "colour" in index else "",
            }
        )
    return out


def zone_for(day: dt.date, periods: list[Period]) -> tuple[str, str]:
    for p in periods:
        if p.start <= day <= p.end:
            return p.tz, p.basis
    return HOME_TZ, "confirmed"


def height_from_flight(flight_ms: float) -> float:
    t = flight_ms / 1000.0
    return 100.0 * G * t * t / 8.0


def clean(jumps: list[dict], athlete: str, periods: list[Period] | None = None) -> list[dict]:
    """Cleaned rows, one per jump, sorted by time. See the module docstring."""
    periods = periods or []
    sessions: dict[dt.date, list[dict]] = defaultdict(list)
    for j in jumps:
        sessions[j["ts_local"].date()].append(j)
    out = []
    for day in sorted(sessions):
        js = sorted(sessions[day], key=lambda j: j["ts_local"])
        tz, basis = zone_for(day, periods)
        median = statistics.median(j["height_cm"] for j in js) if len(js) >= 3 else None
        sid = str(uuid.uuid5(NAMESPACE, f"{athlete}:{day.isoformat()}"))
        for k, j in enumerate(js, start=1):
            local = j["ts_local"].replace(tzinfo=ZoneInfo(tz), fold=0)
            recomputed = height_from_flight(j["flight_ms"])
            flags, notes = [], []
            if abs(recomputed - j["height_cm"]) > HEIGHT_TOLERANCE_CM:
                flags.append("height_flight_mismatch")
                notes.append(f"stated {j['height_cm']} cm, flight time gives {recomputed:.2f} cm")
            limit = OUTLIER_TE_MULTIPLE * TE_WITHIN_SESSION_CM
            if median is not None and abs(j["height_cm"] - median) > limit:
                frames = (j["flight_ms"] - _median_flight(js)) * VIDEO_FPS / 1000.0
                flags.append("suspect_frame_label")
                notes.append(
                    f"{j['height_cm'] - median:+.1f} cm from session median "
                    f"(> {OUTLIER_TE_MULTIPLE:g} x TE {TE_WITHIN_SESSION_CM} cm); "
                    f"flight {frames:+.0f} frames at {VIDEO_FPS:g} fps"
                )
            out.append(
                {
                    "athlete": athlete,
                    "session_date_local": day.isoformat(),
                    "session_id": sid,
                    "idx": k,
                    "ts_local": j["ts_local"].strftime("%Y-%m-%d %H:%M"),
                    "tz": tz,
                    "tz_basis": basis,
                    "ts_utc": local.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "flight_ms": j["flight_ms"],
                    "height_cm": j["height_cm"],
                    "height_from_flight_cm": round(recomputed, 2),
                    "ttt_ms": j.get("ttt_ms"),
                    "rsi_mod": j.get("rsi_mod"),
                    "include": 0 if "suspect_frame_label" in flags else 1,
                    "flags": ";".join(flags),
                    "note": "; ".join(notes),
                    "mjl_colour": j.get("mjl_colour", ""),
                }
            )
    return out


def _median_flight(js: list[dict]) -> float:
    return statistics.median(j["flight_ms"] for j in js)


def write_clean(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=CLEAN_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: "" if r.get(k) is None else r.get(k) for k in CLEAN_FIELDS})


def read_clean(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    needed = {"session_id", "session_date_local", "idx", "ts_utc", "flight_ms", "height_cm", "include"}
    missing = needed - set(rows[0] if rows else {})
    if missing:
        raise ValueError(f"not a cleaned My Jump Lab file (missing {sorted(missing)})")
    for r in rows:
        r["idx"] = int(r["idx"])
        r["include"] = int(r["include"])
        for k in ("flight_ms", "height_cm", "ttt_ms", "rsi_mod"):
            r[k] = _number(r.get(k, ""))
    return rows


def is_clean_file(path: Path) -> bool:
    with path.open(encoding="utf-8-sig") as fh:
        first = fh.readline()
    return "ts_utc" in first and "session_id" in first


def summary(rows: list[dict]) -> dict:
    sessions = {r["session_id"] for r in rows}
    return {
        "jumps": len(rows),
        "sessions": len(sessions),
        "excluded": sum(1 for r in rows if not r["include"]),
        "flagged": sum(1 for r in rows if r["flags"]),
        "first": min(r["session_date_local"] for r in rows) if rows else None,
        "last": max(r["session_date_local"] for r in rows) if rows else None,
    }
