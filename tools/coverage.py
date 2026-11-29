"""Print which data source has data on which day of the monitoring week.

    python tools/coverage.py                      # monitoring week, data/public/
    python tools/coverage.py --start 2026-11-27 --end 2026-12-05

Reads the published files (run tools/export_public.py first to refresh them).
A dot is a day without data. Rest days count for "training" only when they
were logged as a session of 0 minutes; see honestsignal.coverage.
"""

import argparse
import datetime as dt
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "analysis"))

from honestsignal import coverage  # noqa: E402
from honestsignal.constants import MONITOR_END, MONITOR_START  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", type=dt.date.fromisoformat, default=dt.date.fromisoformat(MONITOR_START))
    ap.add_argument("--end", type=dt.date.fromisoformat, default=dt.date.fromisoformat(MONITOR_END))
    ap.add_argument("--data", type=Path, default=REPO / "data" / "public")
    args = ap.parse_args(argv)
    cov = coverage.daily_coverage(coverage.load_tables(args.data), args.start, args.end)
    print(coverage.format_table(cov))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
