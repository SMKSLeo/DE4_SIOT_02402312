"""Which data source has data on which day (data completeness, requirement R8).

Works on the published tables in data/public/ (honestsignal.public), so the
completeness quoted in the report can be checked by anyone.

A day counts for a source when:

- checkin   a morning check-in exists;
- training  a training row exists. Rest days are recorded as a row with
            duration 0 (load 0), so "no row" means "not recorded", not "rest";
- whoop     WHOOP produced a recovery score for that morning;
- node      the node uploaded a test set;
- video     video labels were attached to a node set (a validation day);
- decision  the coach's decision was logged.

Node and video are expected only on test days, so their completeness is
reported against the test days, not against every day of the period.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd

SOURCES = ("checkin", "training", "whoop", "node", "video", "decision")
DAILY = ("checkin", "training", "whoop", "decision")  # expected every day
TEST_DAY = ("node", "video")  # expected on test days only


def _dates(df: pd.DataFrame | None, mask=None) -> set[str]:
    if df is None or df.empty:
        return set()
    if mask is not None:
        df = df[mask(df)]
    return set(df["date"].astype(str))


def load_tables(folder: Path) -> dict[str, pd.DataFrame | None]:
    def read(name: str) -> pd.DataFrame | None:
        p = folder / name
        return pd.read_csv(p) if p.exists() else None

    return {
        "checkins": read("checkins.csv"),
        "training": read("training.csv"),
        "whoop_daily": read("whoop_daily.csv"),
        "cmj_sessions": read("cmj_sessions.csv"),
        "cmj_jumps": read("cmj_jumps.csv"),
        "coach_decisions": read("coach_decisions.csv"),
    }


def daily_coverage(tables: dict[str, pd.DataFrame | None], start: dt.date, end: dt.date) -> pd.DataFrame:
    """One row per day from start to end (inclusive), one boolean column per source."""
    days = pd.date_range(start, end, freq="D").strftime("%Y-%m-%d")
    present = {
        "checkin": _dates(tables.get("checkins")),
        "training": _dates(tables.get("training")),
        "whoop": _dates(tables.get("whoop_daily"), lambda d: d["recovery_pct"].notna()),
        "node": _dates(tables.get("cmj_sessions"), lambda d: d["source"] == "node"),
        "video": _dates(tables.get("cmj_jumps"), lambda d: d["source"] == "video"),
        "decision": _dates(tables.get("coach_decisions")),
    }
    out = pd.DataFrame(
        {s: [d in present[s] for d in days] for s in SOURCES}, index=pd.Index(days, name="date")
    )
    return out


def completeness(cov: pd.DataFrame) -> dict[str, tuple[int, int]]:
    """(days with data, days expected) per source; node and video are counted on test days."""
    test_days = int((cov["node"] | cov["video"]).sum())
    out = {}
    for s in SOURCES:
        expected = test_days if s in TEST_DAY else len(cov)
        out[s] = (int(cov[s].sum()), expected)
    return out


def all_sources_days(cov: pd.DataFrame) -> int:
    """Days on which every daily source and a valid node set are present (usable for fusion)."""
    return int((cov["checkin"] & cov["training"] & cov["whoop"] & cov["node"]).sum())


def format_table(cov: pd.DataFrame) -> str:
    mark = {True: "x", False: "."}
    header = "date        " + "  ".join(f"{s:>8}" for s in SOURCES)
    lines = [header]
    for day, row in cov.iterrows():
        lines.append(f"{day}  " + "  ".join(f"{mark[bool(row[s])]:>8}" for s in SOURCES))
    comp = completeness(cov)
    lines.append("")
    lines.append("complete    " + "  ".join(f"{f'{n}/{m}':>8}" for n, m in (comp[s] for s in SOURCES)))
    lines.append(f"days with check-in, training, WHOOP and a node set: {all_sources_days(cov)}")
    return "\n".join(lines)
