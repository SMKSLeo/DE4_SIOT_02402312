"""Local London time to UTC.

Apps such as My Jump Lab export wall-clock times without a time zone. They
are London local time: GMT in winter, BST (UTC+1) from the last Sunday of
March to the last Sunday of October. The database stores UTC, so a naive
time must be localised before it is stored, or summer records are off by an
hour.
"""

from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

LONDON = ZoneInfo("Europe/London")  # needs the tzdata package on Windows


def london_to_utc(local: dt.datetime) -> dt.datetime:
    """Interpret a naive London wall-clock time and return it in UTC.

    In the repeated hour when clocks go back, the first occurrence (BST) is
    taken; in the skipped hour when clocks go forward, the time is read with
    the offset in force before the change.
    """
    if local.tzinfo is not None:
        return local.astimezone(dt.timezone.utc)
    return local.replace(tzinfo=LONDON, fold=0).astimezone(dt.timezone.utc)
