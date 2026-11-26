import numpy as np
import pandas as pd
import pytest
from honestsignal.agreement import bland_altman, day_split_calibration, go_no_go


def _pairs(bias=1.5, sd=1.2, days=3, per_day=6, seed=0):
    rng = np.random.default_rng(seed)
    video = rng.normal(52, 3, days * per_day)
    node = video + bias + rng.normal(0, sd, video.size)
    return pd.DataFrame(
        {"day": np.repeat([f"d{i}" for i in range(days)], per_day), "node_cm": node, "video_cm": video}
    )


def test_bland_altman_recovers_bias_and_sd():
    p = _pairs(bias=1.5, sd=1.2, days=10, per_day=10)
    ba = bland_altman(p["node_cm"], p["video_cm"])
    assert ba.bias == pytest.approx(1.5, abs=0.3)
    assert ba.sd == pytest.approx(1.2, abs=0.25)
    assert ba.loa_low == pytest.approx(ba.bias - 1.96 * ba.sd)
    assert ba.bias_ci[0] < ba.bias < ba.bias_ci[1]
    assert abs(ba.slope) < 0.2


def test_day_split_never_uses_the_same_day():
    p = _pairs(days=3)
    p.loc[p["day"] == "d0", "node_cm"] += 10  # day 0 alone is off by 10 cm
    cal = day_split_calibration(p)
    d0 = cal[cal["day"] == "d0"]
    # Day 0's correction came from days 1-2 only, so day 0 keeps its 10 cm error.
    assert (d0["node_corrected"] - d0["video_cm"]).mean() == pytest.approx(10, abs=1.5)


def test_go_no_go_uses_sd_not_bias():
    big_bias = _pairs(bias=4.0, sd=1.0, days=2, per_day=6)
    assert go_no_go(big_bias, detected=12, attempted=12).go
    noisy = _pairs(bias=0.0, sd=3.0, days=2, per_day=6)
    res = go_no_go(noisy, detected=12, attempted=12)
    assert not res.go and any("SD" in r for r in res.reasons)
    assert not go_no_go(big_bias, detected=9, attempted=12).go
