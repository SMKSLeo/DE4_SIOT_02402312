import pandas as pd
import pytest
from honestsignal.baseline import KalmanLevel, classify_change, kalman_track, rolling_baseline


def test_warm_up_before_three_sessions():
    b = rolling_baseline(pd.Series([50.0, 51.0]))
    assert not b.ready and "collecting data" in b.message
    assert classify_change(45.0, b, te=1.69, n_today=6, n_base=12).call == "collecting data"


def test_change_call_uses_noise_threshold():
    b = rolling_baseline(pd.Series([52.0, 52.5, 51.5, 52.0]))
    assert b.ready and b.mean == pytest.approx(52.0)
    small = classify_change(51.0, b, te=1.69, n_today=6, n_base=24)
    assert small.call == "within noise"
    assert small.threshold == pytest.approx(1.96 * 1.69 * (1 / 6 + 1 / 24) ** 0.5)
    assert classify_change(49.0, b, te=1.69, n_today=6, n_base=24).call == "real decline"
    assert classify_change(55.0, b, te=1.69, n_today=6, n_base=24).call == "real improvement"


def test_kalman_gain_grows_with_more_jumps_and_longer_gaps():
    k1 = KalmanLevel(mean=52, var=1.0)
    g_few = k1.update(50, r=1.69**2 / 1)
    k2 = KalmanLevel(mean=52, var=1.0)
    g_many = k2.update(50, r=1.69**2 / 6)
    assert g_many > g_few
    k3 = KalmanLevel(mean=52, var=1.0, q_per_day=0.1)
    k3.predict(14)
    assert k3.var == pytest.approx(2.4)


def test_kalman_track_flags_surprising_session():
    s = pd.DataFrame(
        {
            "date": pd.date_range("2026-11-01", periods=6, freq="3D"),
            "mean_cm": [52.0, 52.3, 51.8, 52.1, 52.0, 47.0],
            "n_jumps": [6] * 6,
        }
    )
    out = kalman_track(s, te=1.69)
    assert abs(out["z"].iloc[-1]) > 2.5
    assert out["level_sd"].iloc[-2] < 5.0
