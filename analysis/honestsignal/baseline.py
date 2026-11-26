"""Personal baselines and change detection.

Three ideas, each answering a coach's question:

1. Warm-up ("collecting data"): with fewer than ``min_sessions`` results there
   is no baseline and the dashboard says so instead of guessing.
2. Count-based rolling baseline: tests are sparse and irregular (3 to 9 days
   apart), so the baseline is the last N *sessions*, not the last N days.
3. Kalman level (inverse-variance update): the athlete's true jump capacity is
   a slowly drifting state. Each session is a noisy measurement of it with
   variance TE^2 / n. The update weights the new session against the prior by
   their variances; the prior widens with days elapsed (process noise). This
   is one step of a fitness-fatigue Kalman filter (Kolossa et al. 2017).

Two time scales separate expected from unexpected change: an acute EWMA
(about 3 sessions) against a chronic EWMA (about 10 sessions), the same
logic as fitness-fatigue models.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pandas as pd

from .reliability import mdc

MIN_SESSIONS = 3


@dataclass
class BaselineStatus:
    ready: bool
    n_sessions: int
    mean: float | None
    sd: float | None
    message: str


def rolling_baseline(values: pd.Series, n: int = 6, min_sessions: int = MIN_SESSIONS) -> BaselineStatus:
    """Baseline from the last n sessions *before* today (values in time order, today excluded)."""
    v = values.dropna().to_numpy(dtype=float)[-n:]
    if v.size < min_sessions:
        return BaselineStatus(
            False, int(v.size), None, None, f"collecting data ({v.size}/{min_sessions} sessions)"
        )
    sd = float(v.std(ddof=1)) if v.size > 1 else None
    return BaselineStatus(True, int(v.size), float(v.mean()), sd, f"baseline from last {v.size} sessions")


def ewma(values: pd.Series, span: float) -> pd.Series:
    """Exponentially weighted mean over sessions (span in sessions)."""
    return values.ewm(span=span, adjust=False).mean()


@dataclass
class KalmanLevel:
    """1-D Kalman filter for the athlete's underlying level (random-walk model)."""

    mean: float
    var: float
    q_per_day: float = 0.05  # cm^2/day: how fast true capacity can drift

    def predict(self, days: float) -> None:
        self.var += self.q_per_day * max(days, 0.0)

    def update(self, y: float, r: float) -> float:
        """Fold in a measurement y with variance r. Returns the Kalman gain."""
        k = self.var / (self.var + r)
        self.mean += k * (y - self.mean)
        self.var *= 1 - k
        return k


@dataclass
class ChangeCall:
    delta: float
    threshold: float
    call: str  # "real decline", "within noise", "real improvement", "collecting data"


def classify_change(
    today: float, baseline: BaselineStatus, te: float, n_today: int, n_base: int
) -> ChangeCall:
    """Compare today's mean with the baseline mean against measurement noise.

    The threshold is the 95 % detectable difference between two means with
    n_today and n_base trials: 1.96 * TE * sqrt(1/n_today + 1/n_base).
    """
    if not baseline.ready or baseline.mean is None:
        return ChangeCall(float("nan"), float("nan"), "collecting data")
    delta = today - baseline.mean
    thr = 1.96 * te * math.sqrt(1.0 / n_today + 1.0 / max(n_base, 1))
    if delta <= -thr:
        call = "real decline"
    elif delta >= thr:
        call = "real improvement"
    else:
        call = "within noise"
    return ChangeCall(float(delta), float(thr), call)


def kalman_track(
    sessions: pd.DataFrame, te: float, q_per_day: float = 0.05, prior_sd: float = 5.0
) -> pd.DataFrame:
    """Run the Kalman level over sessions with columns date, mean_cm, n_jumps.

    Adds columns level, level_sd, gain and z (standardised innovation: how
    surprising each session was given the level before it).
    """
    df = sessions.sort_values("date").reset_index(drop=True).copy()
    first = df.iloc[0]
    kf = KalmanLevel(mean=float(first["mean_cm"]), var=prior_sd**2, q_per_day=q_per_day)
    levels, sds, gains, zs = [], [], [], []
    prev_date = pd.Timestamp(first["date"])
    for _, row in df.iterrows():
        date = pd.Timestamp(row["date"])
        kf.predict((date - prev_date).days)
        r = te**2 / max(int(row["n_jumps"]), 1)
        zs.append((row["mean_cm"] - kf.mean) / math.sqrt(kf.var + r))
        gains.append(kf.update(float(row["mean_cm"]), r))
        levels.append(kf.mean)
        sds.append(math.sqrt(kf.var))
        prev_date = date
    df["level"], df["level_sd"], df["gain"], df["z"] = levels, sds, gains, zs
    return df


def session_mdc(te: float, n_jumps: int = 6) -> float:
    """Convenience: MDC between two session means of n_jumps each."""
    return mdc(te, n_jumps)


def acute_chronic(values: pd.Series, acute_span: float = 3, chronic_span: float = 10) -> pd.DataFrame:
    out = pd.DataFrame({"value": values})
    out["acute"] = ewma(values, acute_span)
    out["chronic"] = ewma(values, chronic_span)
    out["acute_minus_chronic"] = out["acute"] - out["chronic"]
    return out


def zscore_vs_baseline(value: float, baseline: BaselineStatus, noise_sd: float) -> float:
    """z of a value against the baseline, using the larger of baseline SD and measurement noise."""
    if not baseline.ready or baseline.mean is None:
        return float("nan")
    sd = max(baseline.sd or 0.0, noise_sd)
    return (value - baseline.mean) / sd if sd > 0 else float("nan")


__all__ = [
    "BaselineStatus",
    "ChangeCall",
    "KalmanLevel",
    "acute_chronic",
    "classify_change",
    "ewma",
    "kalman_track",
    "rolling_baseline",
    "session_mdc",
    "zscore_vs_baseline",
    "MIN_SESSIONS",
]
