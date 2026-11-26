"""Synthetic demo data (no personal data), so the dashboard runs without a
database and the repository can be reviewed safely.

A fitness-fatigue model turns the training log into a hidden fatigue state
that lowers CMJ height, worsens the check-in and raises resting HR. Jump
heights are drawn with the athlete's typical error (1.69 cm).
"""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

TE = 1.69


def demo_data(end: dt.date | None = None, days: int = 70, seed: int = 7) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    end = end or dt.date.today()
    dates = [end - dt.timedelta(days=days - 1 - i) for i in range(days)]

    plan = {
        0: ("gym", "strength", 7, 80),
        1: ("basketball", "technique", 5, 90),
        2: ("gym", "max_power", 6, 70),
        3: ("basketball", "conditioning", 7, 90),
        4: ("gym", "speed", 5, 60),
        5: ("game", "game", 8, 75),
    }
    training, fatigue, f = [], [], 0.0
    for d in dates:
        wd = d.weekday()
        load = 0.0
        if wd in plan:
            kind, intent, srpe, dur = plan[wd]
            srpe = float(np.clip(srpe + rng.normal(0, 0.8), 1, 10))
            dur = float(dur + rng.normal(0, 8))
            load = srpe * dur
            training.append(
                {
                    "day": d.isoformat(),
                    "kind": kind,
                    "intent": intent,
                    "planned_rpe": float(plan[wd][2]),
                    "srpe": round(srpe, 1),
                    "duration_min": round(dur),
                    "contacts": int(rng.integers(40, 160)),
                    "prs": round(float(np.clip(8 - f / 150 + rng.normal(0, 0.7), 1, 10)), 1),
                }
            )
        f = f * np.exp(-1 / 2.5) + load  # fatigue decays with a 2.5-day time constant
        fatigue.append(f)
    fatigue = np.array(fatigue)
    fz = (fatigue - fatigue.mean()) / fatigue.std()

    cmj_sessions, cmj_jumps = [], []
    for i, d in enumerate(dates):
        if d.weekday() not in (0, 3):  # tests on Monday and Thursday, before training
            continue
        level = 52.0 + 0.02 * i - 1.2 * fz[max(i - 1, 0)]
        heights = level + rng.normal(0, TE, 6)
        sid = f"demo-{d.isoformat()}"
        cmj_sessions.append(
            {
                "session_id": sid,
                "date": d.isoformat(),
                "source": "node",
                "n_jumps": 6,
                "mean_cm": float(heights.mean()),
                "sd_cm": float(heights.std(ddof=1)),
                "odr_measured_hz": round(799.4 + rng.normal(0, 0.05), 2),
                "fifo_overflows": 0,
                "mean_ttt_ms": float(820 + 25 * fz[max(i - 1, 0)] + rng.normal(0, 15)),
            }
        )
        for k, h in enumerate(heights, start=1):
            cmj_jumps.append(
                {
                    "session_id": sid,
                    "source": "node",
                    "idx": k,
                    "height_cm": round(float(h), 2),
                    "flight_ms": round(float(np.sqrt(8 * h / 100 / 9.81) * 1000), 1),
                    "ttt_ms": round(float(820 + rng.normal(0, 40)), 1),
                    "flags": 0,
                    "confidence": 1.0,
                }
            )
            if i >= days - 14:  # recent sessions were also filmed (validation)
                cmj_jumps.append(
                    {
                        "session_id": sid,
                        "source": "video",
                        "idx": k,
                        "height_cm": round(float(h - 1.4 + rng.normal(0, 1.2)), 2),
                        "flight_ms": None,
                        "ttt_ms": None,
                        "flags": 0,
                        "confidence": None,
                    }
                )

    checkins = []
    for i, d in enumerate(dates):
        if rng.random() > 0.85:
            continue
        z = fz[i]

        def item(base: float, k: float, z: float = z) -> int:
            return int(np.clip(round(base + k * z + rng.normal(0, 0.6)), 1, 5))

        checkins.append(
            {
                "day": d.isoformat(),
                "sleep": item(2, 0.4),
                "stress": item(2, 0.2),
                "fatigue": item(2.2, 0.8),
                "soreness": item(2.4, 0.7),
                "sharpness": int(np.clip(round(3.3 - 0.7 * z + rng.normal(0, 0.6)), 1, 5)),
                "rhr_bpm": round(float(48 + 2.0 * z + rng.normal(0, 1.4))),
                "weight_kg": round(float(87 + rng.normal(0, 0.4)), 1),
                "pain": 0,
                "notes": None,
            }
        )

    whoop = []
    for i, d in enumerate(dates[-21:], start=days - 21):
        z = fz[i]
        whoop.append(
            {
                "day": d.isoformat(),
                "recovery_pct": int(np.clip(70 - 15 * z + rng.normal(0, 8), 5, 99)),
                "rhr_bpm": round(float(47 + 2.0 * z + rng.normal(0, 1.2))),
                "hrv_rmssd_ms": round(float(95 - 12 * z + rng.normal(0, 8)), 1),
                "sleep_h": round(float(7.3 + rng.normal(0, 0.6)), 1),
                "strain": round(float(10 + 2 * fz[max(i - 1, 0)] + rng.normal(0, 1.5)), 1),
            }
        )

    events = [
        {
            "device_id": "hs-node-01",
            "type": "selftest",
            "received_at": f"{dates[-14].isoformat()}T10:12:00Z",
            "payload": {"odr_hz": 799.41, "gravity_g": 1.003, "checks": {"imu_config": {"v": "PASS"}}},
        }
    ]
    return {
        "cmj_sessions": pd.DataFrame(cmj_sessions),
        "cmj_jumps": pd.DataFrame(cmj_jumps),
        "checkins": pd.DataFrame(checkins),
        "training": pd.DataFrame(training),
        "whoop": pd.DataFrame(whoop),
        "device_events": pd.DataFrame(events),
        "decisions": pd.DataFrame(columns=["day", "decision", "reason", "decided_at"]),
    }
