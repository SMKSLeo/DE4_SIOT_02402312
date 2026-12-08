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
- R1 as revised on 2026-12-08, before any co-test data: every set has >= 5 of
  its 6 jumps detected and <= 1 false trigger; recall and precision are
  reported with exact (Clopper & Pearson, 1934) 95 % intervals, because about
  72 jumps, all detected, would be needed to show recall >= 95 %.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd
from scipy import stats

from .constants import NODE_GO_DETECTION, NODE_GO_MAX_FALSE_PER_SET, NODE_GO_SD_CM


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


def clopper_pearson(x: int, n: int, level: float = 0.95) -> tuple[float, float]:
    """Exact binomial interval for x successes in n trials (Clopper & Pearson, 1934)."""
    if n <= 0 or not 0 <= x <= n:
        raise ValueError("need 0 <= x <= n and n > 0")
    a = 1.0 - level
    lo = 0.0 if x == 0 else float(stats.beta.ppf(a / 2, x, n - x + 1))
    hi = 1.0 if x == n else float(stats.beta.ppf(1 - a / 2, x + 1, n - x))
    return lo, hi


@dataclass
class Detection:
    attempted: int  # jumps on the video
    detected: int  # video jumps the node also found
    false: int  # node triggers with no jump on the video
    sets: int
    min_set_share: float  # lowest share of a set's video jumps that the node found
    max_set_false: int
    recall: float
    recall_ci: tuple[float, float]
    precision: float
    precision_ci: tuple[float, float]
    f1: float


def detection_summary(
    pairs_all: pd.DataFrame, session: str = "session", node: str = "node_cm", video: str = "video_cm"
) -> Detection:
    """Detection counts from aligned rows.

    One row per aligned entry: a pair (both values), a missed jump (video
    only) or a false trigger (node only), with the set in ``session``.
    """
    has_v = pairs_all[video].notna()
    has_n = pairs_all[node].notna()
    attempted = int(has_v.sum())
    detected = int((has_v & has_n).sum())
    false = int((has_n & ~has_v).sum())
    shares, falses = [], []
    for _, g in pairs_all.groupby(session):
        gv, gn = g[video].notna(), g[node].notna()
        if gv.sum():
            shares.append(float((gv & gn).sum() / gv.sum()))
        falses.append(int((gn & ~gv).sum()))
    recall = detected / attempted if attempted else 0.0
    found = detected + false
    precision = detected / found if found else 0.0
    f1 = 2 * recall * precision / (recall + precision) if recall + precision else 0.0
    return Detection(
        attempted=attempted,
        detected=detected,
        false=false,
        sets=len(falses),
        min_set_share=min(shares) if shares else 0.0,
        max_set_false=max(falses) if falses else 0,
        recall=recall,
        recall_ci=clopper_pearson(detected, attempted) if attempted else (0.0, 1.0),
        precision=precision,
        precision_ci=clopper_pearson(detected, found) if found else (0.0, 1.0),
        f1=f1,
    )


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
    detection: Detection | None = None,
    max_false_per_set: int = NODE_GO_MAX_FALSE_PER_SET,
) -> GoNoGo:
    """Apply the go/no-go criteria. Bias is reported, never a failure reason.

    With ``detection`` (per-set counts), R1 is checked set by set, as revised
    on 2026-12-08; without it, the overall detection rate is used.
    """
    reasons = []
    rate = detected / attempted if attempted else 0.0
    if detection is not None:
        if detection.min_set_share < detection_limit - 1e-9:
            reasons.append(
                f"a set had only {detection.min_set_share:.0%} of its jumps detected "
                f"(< {detection_limit:.0%})"
            )
        if detection.max_set_false > max_false_per_set:
            reasons.append(f"a set had {detection.max_set_false} false triggers (> {max_false_per_set})")
    ba = bland_altman(pairs[node].to_numpy(), pairs[video].to_numpy())
    n_days = int(pairs[day].nunique())
    if detection is None and rate < detection_limit:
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
