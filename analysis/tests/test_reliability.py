import numpy as np
import pandas as pd
import pytest
from honestsignal.reliability import combined_error, mdc, pooled_within_sd, te_from_pairs, typical_error


def test_mdc_numbers_used_in_the_plan():
    # Video alone: TE 1.69 cm -> 6-jump MDC 1.9 cm
    assert mdc(1.69, 6) == pytest.approx(1.91, abs=0.01)
    assert mdc(1.69, 1) == pytest.approx(4.68, abs=0.01)
    # Node with SD 2.0 cm -> per-jump 2.62 cm -> 6-jump MDC 3.0 cm
    assert combined_error(1.69, 2.0) == pytest.approx(2.62, abs=0.01)
    assert mdc(combined_error(1.69, 2.0), 6) == pytest.approx(2.96, abs=0.01)
    # Rantalainen et al. (2020) level, SD 2.3 cm -> 3.2 cm
    assert mdc(combined_error(1.69, 2.3), 6) == pytest.approx(3.23, abs=0.01)


def test_pooled_sd_recovers_known_spread():
    rng = np.random.default_rng(1)
    groups = [rng.normal(50 + k, 1.7, 6) for k in range(40)]
    te, dof = pooled_within_sd(groups)
    assert dof == 40 * 5
    assert te == pytest.approx(1.7, rel=0.1)


def test_typical_error_skips_small_sessions():
    df = pd.DataFrame({"session": ["a"] * 3 + ["b"] * 3 + ["c"], "height_cm": [50, 52, 51, 55, 57, 56, 99]})
    out = typical_error(df)
    assert out["sessions"] == 2 and out["te"] == pytest.approx(1.0)


def test_te_from_pairs():
    assert te_from_pairs([1, 2, 3, 4], [1, 2, 3, 4]) == 0.0
    assert te_from_pairs([1, 3], [0, 0]) == pytest.approx(np.std([1, 3], ddof=1) / np.sqrt(2))
