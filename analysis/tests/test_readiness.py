import pandas as pd
from honestsignal.readiness import summarise_day


def _cmj(last_mean):
    return pd.DataFrame(
        {
            "date": ["2026-11-10", "2026-11-13", "2026-11-17", "2026-11-20", "2026-11-24"],
            "mean_cm": [52.0, 52.4, 51.8, 52.2, last_mean],
            "n_jumps": [6, 6, 6, 6, 6],
        }
    )


def test_real_decline_after_heavy_session_is_expected():
    training = pd.DataFrame(
        {"day": ["2026-11-23"], "srpe": [8], "duration_min": [75], "intent": ["strength"]}
    )
    s = summarise_day("2026-11-24", cmj_sessions=_cmj(48.5), training=training)
    cmj = next(x for x in s.signals if x.domain == "CMJ")
    assert cmj.status == "worse" and cmj.expected
    assert "expected after a heavy session" in s.headline and "cm" in s.headline


def test_small_dip_is_within_noise():
    s = summarise_day("2026-11-24", cmj_sessions=_cmj(51.0))
    cmj = next(x for x in s.signals if x.domain == "CMJ")
    assert cmj.status == "normal"
    assert s.headline.startswith("No signal")


def test_collecting_data_with_short_history():
    s = summarise_day("2026-11-24", cmj_sessions=_cmj(50.0).tail(3))
    cmj = next(x for x in s.signals if x.domain == "CMJ")
    assert cmj.status == "collecting data"
