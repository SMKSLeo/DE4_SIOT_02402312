"""Data completeness: which source has data on which day."""

import datetime as dt

import pandas as pd
from honestsignal import coverage

START, END = dt.date(2026, 11, 29), dt.date(2026, 12, 5)


def tables():
    return {
        "checkins": pd.DataFrame({"date": ["2026-11-29", "2026-11-30", "2026-12-01"]}),
        "training": pd.DataFrame(
            {"date": ["2026-11-29", "2026-11-29", "2026-12-01"]}
        ),  # two sessions one day
        "whoop_daily": pd.DataFrame(
            {"date": ["2026-11-29", "2026-11-30", "2026-12-01"], "recovery_pct": [61.0, None, 70.0]}
        ),
        "cmj_sessions": pd.DataFrame(
            {"date": ["2026-11-28", "2026-11-30", "2026-12-01"], "source": ["node", "node", "video"]}
        ),
        "cmj_jumps": pd.DataFrame({"date": ["2026-11-30"], "source": ["video"]}),
        "coach_decisions": None,
    }


def test_one_row_per_day_and_rules_per_source():
    cov = coverage.daily_coverage(tables(), START, END)
    assert list(cov.index) == [f"2026-11-{d}" for d in (29, 30)] + [f"2026-12-0{d}" for d in range(1, 6)]
    assert cov.loc["2026-11-30", "whoop"] == False  # noqa: E712  (no recovery score that morning)
    assert cov.loc["2026-11-29", "training"] and not cov.loc["2026-11-30", "training"]
    assert (
        cov.loc["2026-11-30", "node"] and not cov.loc["2026-12-01", "node"]
    )  # video-only set is not a node set
    assert cov["video"].sum() == 1 and cov["decision"].sum() == 0
    assert "2026-11-28" not in cov.index  # outside the period


def test_node_and_video_count_against_test_days():
    comp = coverage.completeness(coverage.daily_coverage(tables(), START, END))
    assert comp["checkin"] == (3, 7)
    assert comp["whoop"] == (2, 7)
    assert comp["node"] == (1, 1) and comp["video"] == (1, 1)
    assert coverage.all_sources_days(coverage.daily_coverage(tables(), START, END)) == 0


def test_table_prints_every_source():
    text = coverage.format_table(coverage.daily_coverage(tables(), START, END))
    assert "3/7" in text and "checkin" in text and "decision" in text
