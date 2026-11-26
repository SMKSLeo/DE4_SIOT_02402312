"""tools/reproduce.py: numbers from the published files."""

import importlib.util
from pathlib import Path

import pandas as pd
import pytest

REPO = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("reproduce", REPO / "tools" / "reproduce.py")
reproduce = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reproduce)


def test_published_history_reproduces_the_noise_figures():
    """The committed history gives the typical error quoted in docs/validation.md."""
    h = pd.read_csv(REPO / "data" / "public" / "cmj_myjumplab_history.csv")
    v = reproduce.history_numbers(h)
    assert (v["MjlJumps"], v["MjlSessions"], v["MjlExcluded"]) == (55, 15, 1)
    assert v["_te_exact"] == pytest.approx(1.688, abs=0.001)
    assert (v["TEdof"], v["TEsessions"]) == (38, 10)
    assert (v["MDCone"], v["MDCsix"], v["FrameCm"]) == (4.7, 1.9, 0.66)


def jumps_two_days():
    rows = []
    video = {
        "S01": [650.0, 630.0, 660.0, 645.0, 667.0, 634.0],
        "S02": [655.0, 640.0, 662.0, 648.0, 659.0, 641.0],
    }
    noise = [0.4, -0.6, 0.2, -0.3, 0.5, -0.1]
    for k, (session, flights) in enumerate(video.items()):
        date = f"2026-11-2{7 + k}"
        for i, f in enumerate(flights, start=1):
            h = 100 * 9.81 * (f / 1000) ** 2 / 8
            missed = session == "S02" and i == 4
            rows.append(
                dict(
                    athlete="A01",
                    date=date,
                    session=session,
                    source="video",
                    jump=100 + i if missed else i,
                    flight_ms=f,
                    height_cm=round(h, 2),
                    flags=0,
                )
            )
            if not missed:
                rows.append(
                    dict(
                        athlete="A01",
                        date=date,
                        session=session,
                        source="node",
                        jump=i,
                        flight_ms=f + 20,
                        height_cm=round(h + 2.0 + noise[i - 1], 2),
                        flags=0,
                    )
                )
    return pd.DataFrame(rows)


def test_agreement_counts_misses_and_applies_the_go_rule():
    v = reproduce.agreement_numbers(jumps_two_days(), te=1.69)
    assert (v["Attempted"], v["Detected"], v["Pairs"], v["PairDays"]) == (12, 11, 11, 2)
    assert v["Bias"] == pytest.approx(2.0, abs=0.3) and v["SDdiff"] < 1.0
    assert v["GoNoGo"] == "GO" and "SDdiffCal" in v


def test_no_video_labels_yet():
    j = jumps_two_days()
    v = reproduce.agreement_numbers(j[j["source"] == "node"], te=1.69)
    assert "_note_agreement" in v and "Bias" not in v


def test_numbers_file(tmp_path, monkeypatch):
    monkeypatch.setattr(reproduce, "GENERATED", tmp_path)
    reproduce.write_numbers({"TE": 1.69, "MjlFirst": "2026-09-04", "_te_exact": 1.688})
    tex = (tmp_path / "numbers.tex").read_text()
    assert "\\newcommand{\\HsTE}{1.69}" in tex and "_te_exact" not in tex
