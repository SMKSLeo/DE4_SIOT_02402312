"""Daily, noise-aware summary for the coach.

No single readiness score: each domain is shown against the athlete's own
noise, and the coach sees which signals moved and whether the move was
expected from the training plan (Robertson et al. 2017: decision support,
not traffic lights; Rebelo et al. 2026: judge each measure against the
individual's error).

Domains
- Neuromuscular  CMJ session mean vs baseline, threshold from typical error
- Wellness       composite of the five check-in items vs personal baseline
- Cardiac        resting HR vs baseline (WHOOP when available, else check-in)
- Load           yesterday's session: sRPE x minutes and intent tag

"Expected" means the previous session was tagged as heavy (strength, max
power, high volume, game): a dip then is the plan working, not a warning.
The coach records the decision (progress / maintain / adjust / deload).
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field

import pandas as pd

from .baseline import classify_change, rolling_baseline
from .checkin import wellness_composite
from .constants import TE_WITHIN_SESSION_CM

HEAVY_INTENTS = {"strength", "max_power", "high_volume", "game", "conditioning"}
DECISIONS = ("progress", "maintain", "adjust", "deload")


@dataclass
class DomainSignal:
    domain: str
    value: float | None
    baseline: float | None
    delta: float | None
    threshold: float | None
    status: str  # "normal", "worse", "better", "collecting data", "no data"
    expected: bool = False
    detail: str = ""


@dataclass
class DailySummary:
    day: str
    signals: list[DomainSignal] = field(default_factory=list)
    headline: str = ""

    def flagged(self) -> list[DomainSignal]:
        return [s for s in self.signals if s.status == "worse"]


def _previous_session(training: pd.DataFrame, day: dt.date) -> pd.Series | None:
    if training is None or training.empty:
        return None
    prev = training[pd.to_datetime(training["day"]).dt.date < day]
    if prev.empty:
        return None
    last = prev.sort_values("day").iloc[-1]
    if (day - pd.Timestamp(last["day"]).date()).days > 2:
        return None
    return last


def summarise_day(
    day: str | dt.date,
    cmj_sessions: pd.DataFrame | None = None,
    checkins: pd.DataFrame | None = None,
    training: pd.DataFrame | None = None,
    whoop: pd.DataFrame | None = None,
    te_cmj: float = TE_WITHIN_SESSION_CM,
) -> DailySummary:
    d = pd.Timestamp(day).date()
    out = DailySummary(day=d.isoformat())
    prev = _previous_session(training, d) if training is not None else None
    heavy_before = prev is not None and str(prev.get("intent", "")) in HEAVY_INTENTS

    # Neuromuscular: CMJ
    if cmj_sessions is not None and not cmj_sessions.empty:
        s = cmj_sessions.assign(_d=pd.to_datetime(cmj_sessions["date"]).dt.date).sort_values("_d")
        today = s[s["_d"] == d]
        history = s[s["_d"] < d]
        if today.empty:
            out.signals.append(DomainSignal("CMJ", None, None, None, None, "no data", detail="no test today"))
        else:
            row = today.iloc[-1]
            base = rolling_baseline(history["mean_cm"], n=6)
            n_base = int(history["n_jumps"].tail(base.n_sessions).sum()) if base.ready else 0
            call = classify_change(float(row["mean_cm"]), base, te_cmj, int(row["n_jumps"]), max(n_base, 1))
            status = {
                "real decline": "worse",
                "real improvement": "better",
                "within noise": "normal",
            }.get(call.call, "collecting data")
            out.signals.append(
                DomainSignal(
                    "CMJ",
                    float(row["mean_cm"]),
                    base.mean,
                    None if math.isnan(call.delta) else call.delta,
                    None if math.isnan(call.threshold) else call.threshold,
                    status,
                    expected=status == "worse" and heavy_before,
                    detail=f"{int(row['n_jumps'])} jumps; {base.message}",
                )
            )

    # Wellness composite
    if checkins is not None and not checkins.empty:
        c = checkins.assign(_d=pd.to_datetime(checkins["day"]).dt.date).sort_values("_d")
        c = c.assign(composite=[wellness_composite(r) for r in c.to_dict("records")])
        today = c[c["_d"] == d]
        hist = c[c["_d"] < d]["composite"].dropna().tail(14)
        if today.empty or today.iloc[-1]["composite"] is None:
            out.signals.append(
                DomainSignal("Wellness", None, None, None, None, "no data", detail="no check-in")
            )
        else:
            v = float(today.iloc[-1]["composite"])
            base = rolling_baseline(hist, n=14, min_sessions=5)
            if base.ready:
                thr = max(2.0, 1.5 * (base.sd or 0.0))  # 2 points minimum on a 5-25 scale
                delta = v - base.mean
                status = "worse" if delta >= thr else ("better" if delta <= -thr else "normal")
                out.signals.append(
                    DomainSignal(
                        "Wellness",
                        v,
                        base.mean,
                        delta,
                        thr,
                        status,
                        status == "worse" and heavy_before,
                        "composite 5-25, higher = worse",
                    )
                )
            else:
                out.signals.append(
                    DomainSignal("Wellness", v, None, None, None, "collecting data", detail=base.message)
                )

    # Cardiac: resting HR (WHOOP preferred)
    rhr_today, rhr_hist, source = None, None, ""
    if whoop is not None and not whoop.empty and "rhr_bpm" in whoop:
        w = whoop.assign(_d=pd.to_datetime(whoop["day"]).dt.date).sort_values("_d")
        t = w[w["_d"] == d]["rhr_bpm"].dropna()
        if not t.empty:
            rhr_today, rhr_hist, source = (
                float(t.iloc[-1]),
                w[w["_d"] < d]["rhr_bpm"].dropna().tail(7),
                "WHOOP",
            )
    if rhr_today is None and checkins is not None and not checkins.empty and "rhr_bpm" in checkins:
        c = checkins.assign(_d=pd.to_datetime(checkins["day"]).dt.date).sort_values("_d")
        t = c[c["_d"] == d]["rhr_bpm"].dropna()
        if not t.empty:
            rhr_today, rhr_hist, source = (
                float(t.iloc[-1]),
                c[c["_d"] < d]["rhr_bpm"].dropna().tail(7),
                "check-in",
            )
    if rhr_today is not None:
        base = rolling_baseline(rhr_hist, n=7, min_sessions=4)
        if base.ready:
            thr = max(3.0, 2.0 * (base.sd or 0.0))
            delta = rhr_today - base.mean
            status = "worse" if delta >= thr else ("better" if delta <= -thr else "normal")
            out.signals.append(
                DomainSignal(
                    "Resting HR",
                    rhr_today,
                    base.mean,
                    delta,
                    thr,
                    status,
                    status == "worse" and heavy_before,
                    f"source: {source}",
                )
            )
        else:
            out.signals.append(
                DomainSignal(
                    "Resting HR", rhr_today, None, None, None, "collecting data", detail=base.message
                )
            )

    # Load: previous session (context, not judged against a baseline)
    if prev is not None:
        load = float(prev.get("srpe", 0) or 0) * float(prev.get("duration_min", 0) or 0)
        out.signals.append(
            DomainSignal(
                "Load (prev. session)",
                load,
                None,
                None,
                None,
                "info",
                detail=f"sRPE x min (AU); intent: {prev.get('intent', '?')}",
            )
        )

    units = {"CMJ": "cm", "Wellness": "points", "Resting HR": "bpm"}
    worse = out.flagged()
    if not worse:
        out.headline = "No signal outside its noise band today."
    else:
        parts = []
        for s in worse:
            why = "expected after a heavy session" if s.expected else "not explained by the training plan"
            parts.append(
                f"{s.domain} {s.delta:+.1f} {units.get(s.domain, '')} vs baseline "
                f"(noise ±{s.threshold:.1f}): {why}"
            )
        out.headline = "; ".join(parts) + "."
    return out
