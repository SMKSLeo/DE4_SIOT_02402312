"""My Jump Lab cleaning: time zones, order, checks, round trip (synthetic data)."""

import importlib.util
from pathlib import Path

import pytest
from honestsignal import myjumplab as mjl

EXPORT = """Name;Team;Date;Jump type;Jump height (cm);Flight time (ms)
X;Y;06.09.2026, 18:46;CMJ;51.88;650.42
X;Y;06.09.2026, 18:44;CMJ;48.54;629.17
X;Y;06.09.2026, 18:47;Squat jump;40.00;571.00
X;Y;20.10.2026, 20:12;CMJ;51.88;650.42
X;Y;03.11.2026, 20:04;CMJ;49.25;633.75
X;Y;17.11.2026, 21:39;CMJ;55.25;671.25
X;Y;17.11.2026, 21:40;CMJ;59.44;696.25
X;Y;17.11.2026, 21:41;CMJ;69.82;754.58
X;Y;17.11.2026, 21:47;CMJ;53.82;662.50
X;Y;18.11.2026, 18:00;CMJ;60.00;650.42
"""

AWAY = [mjl.Period.parse("2026-08-29..2026-09-27=Asia/Shanghai")]


@pytest.fixture
def export(tmp_path: Path) -> Path:
    p = tmp_path / "export.csv"
    p.write_text(EXPORT, encoding="utf-8")
    return p


def rows(export: Path) -> list[dict]:
    return mjl.clean(mjl.parse_export(export), "A01", AWAY)


def by_time(rs, ts):
    return next(r for r in rs if r["ts_local"] == ts)


def test_only_cmj_and_names_dropped(export):
    parsed = mjl.parse_export(export)
    assert len(parsed) == 9
    fields = {"ts_local", "height_cm", "flight_ms", "ttt_ms", "rsi_mod", "mjl_colour"}
    assert all(set(j) == fields for j in parsed)


def test_time_zone_follows_location(export):
    rs = rows(export)
    assert by_time(rs, "2026-09-06 18:44")["ts_utc"] == "2026-09-06T10:44:00Z"  # China, UTC+8
    assert by_time(rs, "2026-10-20 20:12")["ts_utc"] == "2026-10-20T19:12:00Z"  # London, BST
    assert by_time(rs, "2026-11-03 20:04")["ts_utc"] == "2026-11-03T20:04:00Z"  # London, GMT
    assert by_time(rs, "2026-09-06 18:44")["tz"] == "Asia/Shanghai"


def test_jumps_ordered_within_session_with_stable_ids(export):
    rs = rows(export)
    sept = [r for r in rs if r["session_date_local"] == "2026-09-06"]
    assert [r["ts_local"][-5:] for r in sept] == ["18:44", "18:46"]
    assert [r["idx"] for r in sept] == [1, 2]
    assert sept[0]["session_id"] == rows(export)[0]["session_id"]


def test_suspected_frame_labelling_error_kept_but_excluded(export):
    rs = rows(export)
    bad = by_time(rs, "2026-11-17 21:41")
    assert bad["include"] == 0 and "suspect_frame_label" in bad["flags"]
    others = [r for r in rs if r["session_date_local"] == "2026-11-17" and r is not bad]
    assert all(r["include"] == 1 and not r["flags"] for r in others)


def test_height_that_disagrees_with_flight_time_is_flagged(export):
    r = by_time(rows(export), "2026-11-18 18:00")
    assert "height_flight_mismatch" in r["flags"]
    assert r["height_from_flight_cm"] == pytest.approx(51.88, abs=0.01)
    assert by_time(rows(export), "2026-10-20 20:12")["flags"] == ""


def test_round_trip_and_summary(export, tmp_path):
    out = tmp_path / "clean.csv"
    mjl.write_clean(rows(export), out)
    assert mjl.is_clean_file(out) and not mjl.is_clean_file(export)
    back = mjl.read_clean(out)
    s = mjl.summary(back)
    assert (s["jumps"], s["sessions"], s["excluded"]) == (9, 5, 1)
    assert back[0]["height_cm"] == pytest.approx(48.54)


def test_import_tool_cleans_without_pushing(export, tmp_path, capsys):
    spec = importlib.util.spec_from_file_location(
        "import_myjumplab", Path(__file__).resolve().parents[2] / "tools" / "import_myjumplab.py"
    )
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    out = tmp_path / "clean.csv"
    away = "2026-08-29..2026-09-27=Asia/Shanghai"
    argv = [str(export), "--athlete", "A01", "--away", away, "--out", str(out)]
    assert tool.main(argv) == 0
    assert "9 jumps in 5 sessions" in capsys.readouterr().out
    assert tool.main([str(out), "--athlete", "A01"]) == 0
