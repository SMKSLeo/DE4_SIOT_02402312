import datetime as dt

from honestsignal.checkin import parse_checkin, wellness_composite

TEMPLATE = """日期：11/24/2036
（1-5分）睡眠质量：2
（1-5分）精神压力：2
（1-5分）全身疲劳感：3
（1-5分）肌肉紧张/酸痛僵硬：2
（1-5分）爆发/锐度：3
静息心率：52次/秒
体重：87.3kg
"""


def test_template_with_known_slips_is_corrected():
    res = parse_checkin(TEMPLATE, received=dt.datetime(2026, 11, 24, 19, 49))
    assert res.ok, res.errors
    v = res.values
    assert v["day"] == "2026-11-24"
    assert (v["sleep"], v["stress"], v["fatigue"], v["soreness"], v["sharpness"]) == (2, 2, 3, 2, 3)
    assert v["rhr_bpm"] == 52 and v["weight_kg"] == 87.3
    assert any("2036" in w for w in res.warnings)
    assert any("次/秒" in w for w in res.warnings)


def test_invalid_entries_are_rejected():
    bad = (
        TEMPLATE.replace("睡眠质量：2", "睡眠质量：0")
        .replace("52次/秒", "7000次/分钟")
        .replace("87.3kg", "9t")
    )
    res = parse_checkin(bad, received=dt.datetime(2026, 11, 14, 6, 38))
    assert not res.ok
    assert any("sleep" in e for e in res.errors)
    assert any("resting HR" in e for e in res.errors)
    assert any("weight" in e for e in res.errors)


def test_missing_item_and_pain():
    text = TEMPLATE.replace("（1-5分）爆发/锐度：3\n", "") + "疼痛：3 左膝\n"
    res = parse_checkin(text, received=dt.datetime(2026, 11, 24))
    assert any("sharpness" in e for e in res.errors)
    assert res.values["pain"] == 3 and res.values["pain_location"] == "左膝"


def test_date_far_from_received_day_is_flagged():
    res = parse_checkin(TEMPLATE.replace("11/24/2036", "11/7/2026"), received=dt.datetime(2026, 11, 24))
    assert res.values["day"] == "2026-11-24"
    assert any("differs" in w for w in res.warnings)


def test_composite_orients_sharpness():
    assert wellness_composite({"sleep": 1, "stress": 1, "fatigue": 1, "soreness": 1, "sharpness": 5}) == 5
    assert wellness_composite({"sleep": 5, "stress": 5, "fatigue": 5, "soreness": 5, "sharpness": 1}) == 25
    assert wellness_composite({"sleep": 1}) is None
