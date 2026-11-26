"""Daily check-in: parse pasted text, validate, and correct known slips.

The athlete already sends the PZP wellness check-in as a chat message:

    日期：11/24/2026
    （1-5分）睡眠质量：2
    （1-5分）精神压力：2
    （1-5分）全身疲劳感：2
    （1-5分）肌肉紧张/酸痛僵硬：2
    （1-5分）爆发/锐度：3
    静息心率：52次/分钟
    体重：87.3kg

Pasting that message into the form keeps his habit and removes retyping.
Validation encodes the cleaning rules agreed for the historical data
(siot-dataset-2026-11-24): a wrong year (2036) is corrected to the year the
message was received; "次/秒" is read as beats per minute; a date that does
not match the day received is flagged; impossible values are rejected.

Scales (PZP wellness): sleep, stress, fatigue, soreness 1-5 with 5 = worst;
sharpness 1-5 with 1 = worst.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field

SCORES = {
    "sleep": ("睡眠质量", "sleep"),
    "stress": ("精神压力", "stress"),
    "fatigue": ("全身疲劳感", "疲劳", "fatigue"),
    "soreness": ("肌肉紧张/酸痛僵硬", "酸痛", "soreness"),
    "sharpness": ("爆发/锐度", "爆发锐度", "锐度", "sharpness"),
}
WORST_IS_HIGH = {"sleep": True, "stress": True, "fatigue": True, "soreness": True, "sharpness": False}

_SEP = r"\s*[:：]\s*"


@dataclass
class CheckinParse:
    values: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _find_number(
    text: str, labels: tuple[str, ...], pattern: str = r"(-?\d+(?:\.\d+)?)"
) -> tuple[str, str] | None:
    for label in labels:
        m = re.search(re.escape(label) + _SEP + pattern + r"[ \t]*([^\n]*)", text, flags=re.IGNORECASE)
        if m:
            return m.group(1), m.group(2).strip()
    return None


def parse_checkin(text: str, received: dt.datetime | None = None) -> CheckinParse:
    """Parse one pasted check-in. ``received`` is when it was submitted (local time)."""
    received = received or dt.datetime.now()
    res = CheckinParse()
    v = res.values

    # Date: M/D/YYYY as typed in the template.
    m = re.search(r"日期" + _SEP + r"(\d{1,2})/(\d{1,2})/(\d{4})", text) or re.search(
        r"date" + _SEP + r"(\d{1,2})/(\d{1,2})/(\d{4})", text, flags=re.IGNORECASE
    )
    day = received.date()
    if m:
        month, dom, year = (int(x) for x in m.groups())
        if year != received.year:
            res.warnings.append(f"year {year} corrected to {received.year}")
            year = received.year
        try:
            stated = dt.date(year, month, dom)
        except ValueError:
            res.errors.append(f"invalid date {m.group(0)}")
            stated = received.date()
        if abs((stated - received.date()).days) > 1:
            res.warnings.append(
                f"stated date {stated} differs from the day received {received.date()}; using day received"
            )
        else:
            day = stated
    else:
        res.warnings.append("no date found; using the day received")
    v["day"] = day.isoformat()

    for key, labels in SCORES.items():
        found = _find_number(text, labels, r"(\d+)")
        if not found:
            res.errors.append(f"{key}: missing")
            continue
        score = int(found[0])
        if not 1 <= score <= 5:
            res.errors.append(f"{key}: {score} is outside 1-5")
            continue
        v[key] = score
        if found[1]:
            v.setdefault("notes", [])
            v["notes"].append(f"{labels[0]}: {found[1]}")

    hr = _find_number(text, ("静息心率", "resting hr", "rhr"))
    if hr:
        rhr = float(hr[0])
        unit = hr[1]
        if "秒" in unit or "/s" in unit.lower():
            res.warnings.append("heart-rate unit '次/秒' read as beats per minute")
        if not 25 <= rhr <= 200:
            res.errors.append(f"resting HR {rhr:g} is not plausible")
        else:
            if not 35 <= rhr <= 90:
                res.warnings.append(f"resting HR {rhr:g} bpm is unusual; please check")
            v["rhr_bpm"] = rhr
    else:
        res.warnings.append("resting HR missing")

    w = _find_number(text, ("体重", "weight"))
    if w:
        kg = float(w[0])
        unit = w[1].lower()
        if unit.startswith("t"):
            res.errors.append(f"weight unit '{w[1]}' looks like a typo for kg")
        elif not 40 <= kg <= 160:
            res.errors.append(f"weight {kg:g} kg is not plausible")
        else:
            v["weight_kg"] = kg
    else:
        res.warnings.append("weight missing")

    pain = _find_number(text, ("疼痛", "pain"), r"(\d+)")
    if pain:
        level = int(pain[0])
        if 0 <= level <= 10:
            v["pain"] = level
            if pain[1]:
                v["pain_location"] = pain[1]
        else:
            res.errors.append(f"pain {level} is outside 0-10")

    if "notes" in v:
        v["notes"] = "; ".join(v["notes"])
    return res


def wellness_composite(row: dict) -> int | None:
    """Sum of the five items oriented so that higher is worse (range 5-25).

    A composite is more reliable than single items (Rebelo et al. 2026)."""
    try:
        return (
            int(row["sleep"])
            + int(row["stress"])
            + int(row["fatigue"])
            + int(row["soreness"])
            + (6 - int(row["sharpness"]))
        )
    except (KeyError, TypeError, ValueError):
        return None
