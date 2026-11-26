"""Measurement reliability: how big must a change be before it is real?

Hopkins (2000), Measures of reliability in sports medicine and science.

    typical error (TE)       SD of repeated measurements within a person
    TE of a mean of n trials TE / sqrt(n)
    minimal detectable change between two means (95 %):
                             MDC = 1.96 * sqrt(2) * TE / sqrt(n)
    combined error of a measurement that adds its own error to the
    athlete's trial-to-trial variation:   sqrt(TE_bio^2 + SD_method^2)

For the athlete's history (My Jump Lab, 240 fps): TE = 1.69 cm, so the mean
of 6 jumps must change by 1.9 cm to exceed noise. A node whose height error
has SD 2.0 cm raises the per-jump error to 2.6 cm and the 6-jump MDC to 3.0 cm.
"""

from __future__ import annotations

import math
from collections.abc import Iterable

import numpy as np
import pandas as pd


def pooled_within_sd(groups: Iterable[Iterable[float]]) -> tuple[float, int]:
    """Pooled within-group SD and its degrees of freedom (groups with < 2 values are skipped)."""
    num, dof = 0.0, 0
    for g in groups:
        x = np.asarray(list(g), dtype=float)
        if x.size < 2:
            continue
        num += float(((x - x.mean()) ** 2).sum())
        dof += x.size - 1
    if dof == 0:
        raise ValueError("need at least one group with two or more values")
    return math.sqrt(num / dof), dof


def typical_error(df: pd.DataFrame, value: str = "height_cm", group: str = "session", min_n: int = 3) -> dict:
    """Within-session typical error from repeated jumps (pooled SD), with CV %."""
    groups = [g[value].to_numpy() for _, g in df.groupby(group) if len(g) >= min_n]
    te, dof = pooled_within_sd(groups)
    mean = float(np.concatenate(groups).mean())
    return {"te": te, "dof": dof, "sessions": len(groups), "mean": mean, "cv_pct": 100.0 * te / mean}


def te_of_mean(te: float, n: int) -> float:
    return te / math.sqrt(n)


def mdc(te: float, n: int = 1, z: float = 1.96) -> float:
    """Minimal detectable change between two means of n trials each."""
    return z * math.sqrt(2.0) * te / math.sqrt(n)


def combined_error(te_bio: float, sd_method: float) -> float:
    """Per-trial error when a method adds its own independent error."""
    return math.hypot(te_bio, sd_method)


def swc(between_sd: float, factor: float = 0.2) -> float:
    """Smallest worthwhile change (0.2 x between-occasion SD, Hopkins)."""
    return factor * between_sd


def te_from_pairs(trial1: Iterable[float], trial2: Iterable[float]) -> float:
    """Typical error from two trials per subject/occasion: SD(diff) / sqrt(2)."""
    d = np.asarray(list(trial1), dtype=float) - np.asarray(list(trial2), dtype=float)
    return float(np.std(d, ddof=1) / math.sqrt(2.0))
