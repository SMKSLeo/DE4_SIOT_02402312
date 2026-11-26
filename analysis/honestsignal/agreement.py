"""Agreement between the node and video (My Jump Lab, 240 fps).

Bland & Altman (1986): plot each difference against the pair mean; report
the mean difference (bias), the SD of the differences, and the 95 % limits
of agreement, bias +/- 1.96 SD. Confidence intervals follow Bland & Altman
(1999): SE(bias) = SD / sqrt(n), SE(limit) ~ sqrt(3 SD^2 / n).

The validation logic (docs/validation.md):
- the bias is a calibration constant, estimated on earlier days and applied
  to later days (never on jumps from the same day: no leakage);
- the random part (SD of the differences) decides what the node can detect;
- go/no-go on 2026-11-30: >= 5 of 6 jumps detected, SD of differences <= 2 cm.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd
from scipy import stats

from .constants import NODE_GO_DETECTION, NODE_GO_SD_CM


@dataclass
class BlandAltman:
    n: int
    bias: float
    sd: float
    loa_low: float
    loa_high: float
    bias_ci: tuple[float, float]
    loa_low_ci: tuple[float, float]
    loa_high_ci: tuple[float, float]
    slope: float  # regression of difference on mean (proportional bias)
    slope_p: float
    r: float  # Pearson correlation of the two methods

    def as_dict(self) -> dict:
        return asdict(self)


def bland_altman(method: np.ndarray, reference: np.ndarray, z: float = 1.96) -> BlandAltman:
    a = np.asarray(method, dtype=float)
    b = np.asarray(reference, dtype=float)
    if a.shape != b.shape or a.size < 3:
        raise ValueError("need at least three paired measurements")
    d = a - b
    m = (a + b) / 2
    n = d.size
    bias = float(d.mean())
    sd = float(d.std(ddof=1))
    t = float(stats.t.ppf(0.975, n - 1))
    se_bias = sd / math.sqrt(n)
    se_loa = math.sqrt(3 * sd * sd / n)
    lo, hi = bias - z * sd, bias + z * sd
    reg = stats.linregress(m, d)
    return BlandAltman(
        n=n,
        bias=bias,
        sd=sd,
        loa_low=lo,
        loa_high=hi,
        bias_ci=(bias - t * se_bias, bias + t * se_bias),
        loa_low_ci=(lo - t * se_loa, lo + t * se_loa),
        loa_high_ci=(hi - t * se_loa, hi + t * se_loa),
        slope=float(reg.slope),
        slope_p=float(reg.pvalue),
        r=float(np.corrcoef(a, b)[0, 1]),
    )


def day_split_calibration(
    pairs: pd.DataFrame, node: str = "node_cm", video: str = "video_cm", day: str = "day"
) -> pd.DataFrame:
    """Leave-one-day-out bias correction.

    For each day, the bias is estimated from all *other* days and subtracted
    from that day's node values. Returns the pairs with a ``node_corrected``
    column, so the agreement after correction is measured on data that did
    not set the correction.
    """
    out = pairs.copy()
    out["node_corrected"] = np.nan
    days = sorted(out[day].unique())
    if len(days) < 2:
        raise ValueError("need at least two days for a day-split calibration")
    for d in days:
        train = out[out[day] != d]
        bias = float((train[node] - train[video]).mean())
        mask = out[day] == d
        out.loc[mask, "node_corrected"] = out.loc[mask, node] - bias
    return out


@dataclass
class GoNoGo:
    go: bool
    detection_rate: float
    sd_diff: float
    bias: float
    days: int
    pairs: int
    reasons: list[str]


def go_no_go(
    pairs: pd.DataFrame,
    detected: int,
    attempted: int,
    node: str = "node_cm",
    video: str = "video_cm",
    day: str = "day",
    sd_limit: float = NODE_GO_SD_CM,
    detection_limit: float = NODE_GO_DETECTION,
) -> GoNoGo:
    """Apply the 2026-11-30 criteria. Bias is reported, never a failure reason."""
    reasons = []
    rate = detected / attempted if attempted else 0.0
    ba = bland_altman(pairs[node].to_numpy(), pairs[video].to_numpy())
    n_days = int(pairs[day].nunique())
    if rate < detection_limit:
        reasons.append(f"detected {detected}/{attempted} jumps (< {detection_limit:.0%})")
    if ba.sd > sd_limit:
        reasons.append(f"SD of differences {ba.sd:.2f} cm > {sd_limit:.1f} cm")
    if n_days < 2:
        reasons.append("fewer than two test days")
    if len(pairs) < 10:
        reasons.append("fewer than ten paired jumps")
    return GoNoGo(
        go=not reasons,
        detection_rate=rate,
        sd_diff=ba.sd,
        bias=ba.bias,
        days=n_days,
        pairs=len(pairs),
        reasons=reasons,
    )
