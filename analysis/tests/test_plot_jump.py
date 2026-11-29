"""tools/plot_jump.py on a simulated set written as a node raw file."""

import importlib.util
from pathlib import Path

import pytest
from honestsignal.detector import DetectorConfig, detect
from honestsignal.rawfile import RawWindow, write_hsr
from honestsignal.simulate import SimConfig, simulate_set, typical_set

matplotlib = pytest.importorskip("matplotlib")

REPO = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("plot_jump", REPO / "tools" / "plot_jump.py")
plot_jump = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plot_jump)

FS = 805.2  # the node's real rate; the firmware cuts windows at the nominal rate


@pytest.fixture
def raw_set(tmp_path):
    sim = simulate_set(typical_set(3, seed=3), SimConfig(fs_hz=FS, seed=3))
    windows = []
    for j in detect(
        sim.frames, DetectorConfig(fs_hz=800.0)
    ).jumps:  # as on the node: 1 s before onset, 1 s after
        a, b = int(j.onset_sample - FS), int(j.landing_sample + FS)
        windows.append(RawWindow(j.index, j.flags, a, sim.frames[a:b]))
    path = tmp_path / "set.hsr"
    write_hsr(path, windows, odr_hz=FS, total_frames=len(sim.frames))
    return path, sim


def test_single_jump_with_video_on_the_flash_clock(raw_set, tmp_path, capsys):
    path, sim = raw_set
    truth = sim.truth[1]
    video = [str(round(truth.takeoff_s * 240)), str(round(truth.landing_s * 240))]
    out = tmp_path / "w.pdf"
    assert (
        plot_jump.main([str(path), "--jump", "2", "--video", *video, "--flash", "0", "--out", str(out)]) == 0
    )
    text = capsys.readouterr().out
    assert out.stat().st_size > 1000
    assert "phases: unweighting" in text
    # The node's threshold crossing leaves before the video take-off frame and lands with it.
    line = next(x for x in text.splitlines() if x.startswith("video:"))
    takeoff_ms = float(line.split("take-off ")[1].split(" ms")[0])
    landing_ms = float(line.split("landing ")[1].split(" ms")[0])
    assert -40 < takeoff_ms < 0 and abs(landing_ms) < 5


def test_node_flight_matches_the_detector_at_the_measured_rate(raw_set, tmp_path, capsys):
    path, sim = raw_set
    plot_jump.main([str(path), "--jump", "1", "--out", str(tmp_path / "w.pdf")])
    text = capsys.readouterr().out
    flight = float(text.split("flight ")[1].split(" ms")[0])
    full = detect(sim.frames, DetectorConfig(fs_hz=FS)).jumps[0]
    assert flight == pytest.approx(1000 * full.flight_s, abs=0.05)


def test_overlay_and_missing_jump(raw_set, tmp_path, capsys):
    path, _ = raw_set
    assert plot_jump.main([str(path), "--overlay", "--out", str(tmp_path / "o.pdf")]) == 0
    assert "3 jumps" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="no jump 9"):
        plot_jump.main([str(path), "--jump", "9", "--out", str(tmp_path / "x.pdf")])
